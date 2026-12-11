"""Browse: model picker options, quota, parts search, mods, profile (phases 3-4)."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from backend.auth import current_user
from kerbal_copilot.config import settings
from kerbal_copilot.llm import model_options

router = APIRouter(tags=["browse"])


def _db(request: Request):
    return request.app.state.parts_db


def _user_db(request: Request):
    return request.app.state.user_db


@router.get("/models")
def models(uid: int = Depends(current_user)) -> list[dict]:
    """(label, id) pairs for the chat composer's model picker (§7.11: labels only)."""
    return [{"label": label, "id": model_id} for label, model_id in model_options(40)]


@router.get("/quota")
def quota(request: Request, uid: int = Depends(current_user)) -> dict:
    """Requests made today against the shared key's daily free-tier budget."""
    used = _user_db(request).requests_today()
    return {"used": used, "limit": settings.daily_request_budget}


@router.get("/parts")
def search_parts(request: Request, query: str = "", role: str | None = None,
                 limit: int = 25) -> list[dict]:
    return _db(request).search(query or "", role=role or None, limit=limit)


@router.get("/mods")
def mods(request: Request) -> list[dict]:
    return _db(request).mods()


class ProfileIn(BaseModel):
    game_mode: str | None = None
    unlocked_tech: str | None = None
    preferences: str | None = None


@router.get("/profile")
def get_profile(request: Request, uid: int = Depends(current_user)) -> dict:
    return _user_db(request).get_facts(uid)


@router.put("/profile")
def set_profile(request: Request, body: ProfileIn,
                uid: int = Depends(current_user)) -> dict:
    db = _user_db(request)
    for key, value in (("game_mode", body.game_mode), ("unlocked_tech", body.unlocked_tech),
                       ("preferences", body.preferences)):
        if value is not None:
            db.set_fact(key, value, user_id=uid)
    return db.get_facts(uid)
