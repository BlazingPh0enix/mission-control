"""Sign-up, login, logout and /me (phase 1 of MIGRATION.md).

Sessions are signed httpOnly cookies (backend.auth); passwords are argon2id-hashed.
Failures are deliberately generic so callers can't enumerate accounts.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pwdlib import PasswordHash
from pydantic import BaseModel, EmailStr, Field

from backend.auth import current_user
from kerbal_copilot.llm import model_details

router = APIRouter(prefix="/auth", tags=["auth"])

# 2-32 chars, must start with a letter/digit; dot, dash, underscore allowed after
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,31}$")
_hasher = PasswordHash.recommended()
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-parity")


class SignupIn(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=128)
    # Whether this account has OpenRouter credits (paid models) or runs free models
    has_credits: bool = False
    # Informational wallet size in USD (drives the tier choice in the UI)
    credit_wallet: float | None = Field(default=None, ge=0, le=1_000_000)


class LoginIn(BaseModel):
    username: str
    password: str


class CreditsIn(BaseModel):
    has_credits: bool
    wallet: float | None = Field(default=None, ge=0, le=1_000_000)


class ModelIn(BaseModel):
    model: str | None = Field(default=None, max_length=160)


class UserOut(BaseModel):
    id: int
    username: str
    email: str | None
    is_admin: bool
    has_openrouter_key: bool = False
    has_credits: bool = False
    credit_wallet: float | None = None
    custom_model: str | None = None


def _db(request: Request):
    return request.app.state.user_db


def _user_out(user: dict) -> UserOut:
    return UserOut(id=user["id"], username=user["username"], email=user["email"],
                   is_admin=bool(user.get("is_admin")),
                   has_openrouter_key=bool(user.get("openrouter_key_enc")),
                   has_credits=bool(user.get("has_credits")),
                   credit_wallet=user.get("credit_wallet"),
                   custom_model=user.get("custom_model"))


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, request: Request) -> UserOut:
    if not USERNAME_RE.fullmatch(body.username.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Username must be 2-32 chars: letters, digits, . - _")
    try:
        uid = _db(request).create_user(
            body.username.strip(), body.email, _hasher.hash(body.password),
            has_credits=1 if body.has_credits else 0,
            credit_wallet=body.credit_wallet)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    request.session.clear()  # rotate: a fresh session id for the new account
    request.session["uid"] = uid
    user = _db(request).get_user_by_id(uid) or {}
    return _user_out(user)


@router.post("/login")
def login(body: LoginIn, request: Request) -> UserOut:
    user = _db(request).get_user_by_username(body.username.strip())
    if user is None:
        _hasher.verify(body.password, _DUMMY_HASH)  # burn the same time as a real check
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    if not _hasher.verify(body.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    request.session.clear()
    request.session["uid"] = user["id"]
    return _user_out(user)


@router.put("/credits")
def set_credits(body: CreditsIn, request: Request,
                uid: int = Depends(current_user)) -> UserOut:
    """Switch an account between the free-model pool and the curated paid list,
    and (optionally) record the wallet size shown across the UI."""
    _db(request).set_credits(uid, body.has_credits, body.wallet)
    return _user_out(_db(request).get_user_by_id(uid) or {})


@router.put("/model")
def set_model(body: ModelIn, request: Request,
              uid: int = Depends(current_user)) -> dict:
    """Pin one specific OpenRouter model by its id (or clear the pin with null).

    The id is checked against OpenRouter's live list; free accounts may only pin
    :free models because paid fallbacks are disabled for them.
    """
    db = _db(request)
    user = db.get_user_by_id(uid) or {}
    credited = bool(user.get("has_credits")) or bool(user.get("is_admin"))
    if body.model is None:
        db.set_custom_model(uid, None)
        return {"custom_model": None, "details": None}
    model_id = body.model.strip()
    details = model_details(model_id)
    if details is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"OpenRouter has no model '{model_id}' — copy the id "
                            "exactly (e.g. deepseek/deepseek-v4-flash)")
    if not details["supports_tools"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"{model_id} does not support tool calling, which the "
                            "copilot needs")
    if not credited and not details["free"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"{model_id} is a paid model — enable 'I have credits' "
                            "first (free accounts never spend money)")
    db.set_custom_model(uid, model_id)
    return {"custom_model": model_id, "details": details}


@router.post("/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(request: Request, uid: int = Depends(current_user)) -> UserOut:
    user = _db(request).get_user_by_id(uid)
    if user is None:  # the account was deleted while the session stayed valid
        request.session.clear()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return _user_out(user)
