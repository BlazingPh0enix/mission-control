"""Chats: CRUD, history and the streaming turn (phases 2-3).

Every route scopes through current_user — a chat that exists but belongs to
someone else is indistinguishable from one that doesn't exist (§7 of MIGRATION.md).
"""
import asyncio
import json

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.auth import current_user
from kerbal_copilot.config import settings

router = APIRouter(prefix="/chats", tags=["chats"])


class ChatIn(BaseModel):
    title: str = Field(default="New design", max_length=80)


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class StreamIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    model: str | None = Field(default=None, max_length=200)


def _db(request: Request):
    return request.app.state.user_db


def _get_or_404(request: Request, uid: int, chat_id: int) -> dict:
    chat = _db(request).get_chat(uid, chat_id)
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


@router.get("")
def list_chats(request: Request, uid: int = Depends(current_user)) -> list[dict]:
    return _db(request).list_chats(uid)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_chat(request: Request, uid: int = Depends(current_user),
                body: ChatIn | None = None) -> dict:
    title = (body.title.strip() if body and body.title.strip() else None) or "New design"
    chat_id = _db(request).create_chat(uid, title)
    return _get_or_404(request, uid, chat_id)


@router.get("/{chat_id}")
def get_chat(request: Request, chat_id: int,
             uid: int = Depends(current_user)) -> dict:
    chat = _get_or_404(request, uid, chat_id)
    return {**chat, "messages": _db(request).chat_messages(uid, chat_id)}


@router.patch("/{chat_id}")
def rename_chat(request: Request, chat_id: int, body: RenameIn,
                uid: int = Depends(current_user)) -> dict:
    _get_or_404(request, uid, chat_id)
    _db(request).rename_chat(uid, chat_id, body.title.strip())
    return _get_or_404(request, uid, chat_id)


@router.delete("/{chat_id}")
def delete_chat(request: Request, chat_id: int, uid: int = Depends(current_user)) -> dict:
    try:
        _db(request).delete_chat(uid, chat_id)
    except KeyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found") from exc
    return {"ok": True}


# streaming turn (phase 3) -------------------------------------------------------------

def _owned_chat(chat_id: int, request: Request,
                uid: int = Depends(current_user)) -> dict:
    """Dependency: 404 (not 403) when the chat doesn't exist or isn't ours."""
    chat = request.app.state.user_db.get_chat(uid, chat_id)
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


def _sse(event: str, data) -> bytes:
    """One ServerSentEvent frame in the wire format the SPA parser expects."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


_DONE = object()  # sentinel: the worker has drained the agent generator


@router.post("/{chat_id}/stream")
async def stream_chat(
    request: Request,
    body: StreamIn,
    chat: dict = Depends(_owned_chat),  # noqa: B008 - FastAPI dependency injection
    uid: int = Depends(current_user),
):
    """One agent turn as an SSE stream: delta / status / result / error / done.

    The sync agent generator is pumped through a worker thread so the event loop
    never blocks (§9 of MIGRATION.md), and the assistant turn is persisted inside
    that worker — a disconnected client still keeps its history. (A plain
    StreamingResponse with our own SSE encoder, because FastAPI's built-in SSE
    producer mis-detects async-generator endpoints that use Depends.)
    """
    user_db = request.app.state.user_db
    chat_id = chat["id"]

    # BYOK (§7.11): users must bring their own OpenRouter key. The seeded admin
    # account keeps access to the server key from .env.
    user = user_db.get_user_by_id(uid)
    api_key = None
    if user and user.get("openrouter_key_enc"):
        try:
            api_key = user_db.decrypt_openrouter_key(user["openrouter_key_enc"])
        except ValueError as exc:  # SECRET_KEY rotated: the stored key is unreadable
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Saved key can no longer be read — reconnect it") from exc
    if api_key is None and not (user and user.get("is_admin")):
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, "BYOK required")
    has_credits = bool(user.get("has_credits")) or bool(user and user.get("is_admin"))

    # Model policy: free accounts may only pin :free models; credited/admin
    # accounts may pin anything OpenRouter offers.
    if body.model and not has_credits and not body.model.endswith(":free"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"{body.model} is a paid model — this account is free-tier only")

    history = user_db.agent_history(uid, chat_id)  # before the new user message
    message = body.message.strip()
    auto_title = message[:48]
    from kerbal_copilot.agent import Agent  # cheap: no network at construction

    def run_turn():
        agent = Agent(request.app.state.parts_db, user_db, request.app.state.kb,
                      user_id=uid, api_key=api_key, has_credits=has_credits)
        if chat["title"] == "New design" and auto_title:
            user_db.rename_chat(uid, chat_id, auto_title)
        user_db.add_chat_message(uid, chat_id, "user", message)
        for ev in agent.stream_run(message, history, model=body.model or None):
            if ev["type"] == "result":
                text, build, report = ev["value"]
                user_db.add_chat_message(
                    uid, chat_id, "assistant", text,
                    build=build.model_dump() if build else None,
                    report=report.model_dump() if report else None)
                yield {"type": "result", "payload": {
                    "text": text,
                    "build": build.model_dump() if build else None,
                    "report": report.model_dump() if report else None,
                    "quota": {"used": user_db.requests_today(),
                              "limit": settings.daily_request_budget},
                }}
            else:
                yield ev

    async def event_gen():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        _DONE = object()  # sentinel: the worker has drained the agent generator

        def worker():
            try:
                for ev in run_turn():
                    if ev["type"] == "delta":
                        frame = _sse("delta", ev["text"])
                    elif ev["type"] == "status":
                        frame = _sse("status", ev["text"])
                    elif ev["type"] == "error":
                        frame = _sse("error", {"error": ev["text"]})
                    else:  # result
                        frame = _sse("result", ev["payload"])
                    loop.call_soon_threadsafe(queue.put_nowait, frame)
            except Exception as exc:  # stream errors reach the client as SSE
                loop.call_soon_threadsafe(
                    queue.put_nowait, _sse("error", {"error": str(exc)}))
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, _DONE)

        thread_task = asyncio.create_task(anyio.to_thread.run_sync(worker))
        try:
            while True:
                frame = await queue.get()
                if frame is _DONE:  # sentinel after the final frame
                    break
                yield frame
        finally:
            thread_task.cancel()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
