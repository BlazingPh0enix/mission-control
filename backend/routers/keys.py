"""BYOK: users store and use their own OpenRouter key (encrypted at rest).

Bring-your-own-key keeps the service free: every account pays its own way with
OpenRouter's free tier. Keys are validated against OpenRouter before being stored,
then encrypted with a Fernet key derived from SECRET_KEY (backend/crypto.py).
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pwdlib import PasswordHash  # noqa: F401  (import parity with auth router)
from pydantic import BaseModel, Field

from backend.auth import current_user
from backend.crypto import decrypt, encrypt
from kerbal_copilot.llm import key_info

log = logging.getLogger(__name__)
router = APIRouter(prefix="/keys", tags=["keys"])

_hasher = PasswordHash.recommended()
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-parity")


class KeyIn(BaseModel):
    api_key: str = Field(min_length=20, max_length=200,
                         description="sk-or-v1-… key from openrouter.ai/keys")


def _db(request: Request):
    return request.app.state.user_db


def _user_key(request: Request, uid: int) -> str | None:
    """The caller's decrypted OpenRouter key, if they added one."""
    user = _db(request).get_user_by_id(uid)
    enc = user.get("openrouter_key_enc") if user else None
    if not enc:
        return None
    try:
        return decrypt(enc)
    except ValueError as exc:
        log.warning("Failed to decrypt stored key for user %s: %s", uid, exc)
        return None


def _masked(key: str) -> str:
    return f"{key[:8]}…{key[-4:]}" if len(key) > 12 else "•••"


@router.get("/openrouter")
def get_key(request: Request, uid: int = Depends(current_user)) -> dict:
    """Key status plus live usage info from OpenRouter for the caller's key."""
    key = _user_key(request, uid)
    info = {}
    if key:
        try:
            info = key_info(api_key=key)
        except Exception as exc:
            info = {"error": f"OpenRouter rejected this key: {exc}"}
    return {"has_key": key is not None,
            "masked": _masked(key) if key else None,
            "info": info,
            "free_models_hint": "https://openrouter.ai/models?max_price=0"}


@router.put("/openrouter")
def set_key(request: Request, body: KeyIn, uid: int = Depends(current_user)) -> dict:
    """Validate the key against OpenRouter, then store it encrypted."""
    key = body.api_key.strip()
    try:
        info = key_info(api_key=key)  # invalid keys → HTTPStatusError here
    except Exception as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"OpenRouter rejected this key: {exc}") from exc
    _db(request).set_openrouter_key(uid, encrypt(key))
    return {"has_key": True, "masked": _masked(key), "info": info}


@router.delete("/openrouter")
def remove_key(request: Request, uid: int = Depends(current_user)) -> dict:
    _db(request).delete_openrouter_key(uid)
    return {"has_key": False}


@router.get("/openrouter/info")
def key_usage(request: Request, uid: int = Depends(current_user)) -> dict:
    """Live usage info for the caller's key (the quota line in the composer)."""
    key = _user_key(request, uid)
    if not key:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "No OpenRouter key configured for this account")
    try:
        info = key_info(api_key=key)
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return {"info": info}
