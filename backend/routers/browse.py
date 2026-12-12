"""Browse: model picker options, quota, parts search, mods, profile (phases 3-4)."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from backend.auth import current_user
from kerbal_copilot.config import settings
from kerbal_copilot.llm import key_info, model_details, model_options

router = APIRouter(tags=["browse"])


def _db(request: Request):
    return request.app.state.parts_db


def _user_db(request: Request):
    return request.app.state.user_db


@router.get("/models")
def models(request: Request, uid: int = Depends(current_user)) -> list[dict]:
    """Model picker options for THIS account.

    Credited accounts (and the admin, who runs on the server key) see only the
    short curated list; everyone else sees free models only. The list is capped
    so the picker stays scannable (§7.11: labels only).
    """
    user = _user_db(request).get_user_by_id(uid) or {}
    if user.get("is_admin"):
        mode, limit = "all", 40
    elif user.get("has_credits"):
        mode, limit = "credits", 3
    else:
        mode, limit = "free", 4
    options = [{"label": label, "id": model_id}
               for label, model_id in model_options(limit, mode=mode)]
    custom = user.get("custom_model")
    if custom and not any(o["id"] == custom for o in options):
        details = model_details(custom)
        if details:
            label = (custom + " · free") if details["free"] else \
                (f"{custom} · ${details['prompt_price']:.2f} in / "
                 f"${details['completion_price']:.2f} out per 1M")
        else:
            label = custom
        options.append({"label": f"Pinned: {label}", "id": custom})
    return options


@router.get("/quota")
def quota(request: Request, uid: int = Depends(current_user)) -> dict:
    """Where this account's spend sits.

    Free accounts run on the shared server key, so the server's daily budget is
    the honest number. BYOK accounts are billed by OpenRouter against their own
    key — report that instead of a cap they do not have.
    """
    user = _user_db(request).get_user_by_id(uid) or {}
    credited = bool(user.get("has_credits")) or bool(user.get("is_admin"))
    if user.get("openrouter_key_enc"):
        try:
            key = _user_db(request).decrypt_openrouter_key(user["openrouter_key_enc"])
            info = key_info(api_key=key)
            return {"kind": "user_key", "usage": info.get("usage"),
                    "limit": info.get("limit"), "has_credits": credited,
                    "wallet": user.get("credit_wallet")}
        except Exception as exc:  # rotated SECRET_KEY or a revoked key
            return {"kind": "user_key", "error": str(exc), "has_credits": credited,
                    "wallet": user.get("credit_wallet")}
    return {"kind": "shared", "used": _user_db(request).requests_today(),
            "limit": settings.daily_request_budget, "has_credits": credited,
            "wallet": user.get("credit_wallet")}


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
