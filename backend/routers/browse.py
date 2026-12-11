"""Browse: model picker options, quota, parts search, mods, profile (phases 3-4)."""
from fastapi import APIRouter, Depends, Request

from backend.auth import current_user
from kerbal_copilot.config import settings
from kerbal_copilot.llm import model_options

router = APIRouter(tags=["browse"])


def _db(request: Request):
    return request.app.state.user_db


@router.get("/models")
def models(uid: int = Depends(current_user)) -> list[dict]:
    """(label, id) pairs for the chat composer's model picker (§7.11: labels only)."""
    return [{"label": label, "id": model_id} for label, model_id in model_options(40)]


@router.get("/quota")
def quota(request: Request, uid: int = Depends(current_user)) -> dict:
    """Requests made today against the shared key's daily free-tier budget."""
    used = _db(request).requests_today()
    return {"used": used, "limit": settings.daily_request_budget}
