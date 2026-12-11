"""Chats: CRUD + history (phase 2). Streaming lands in phase 3.

Every route scopes through current_user — a chat that exists but belongs to
someone else is indistinguishable from one that doesn't exist (§7 of MIGRATION.md).
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.auth import current_user

router = APIRouter(prefix="/chats", tags=["chats"])


class ChatIn(BaseModel):
    title: str = Field(default="New design", max_length=80)


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)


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
