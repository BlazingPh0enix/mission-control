"""Session handling and the current-user dependency.

``request.session["uid"]`` is set by the /api/auth router (sign-up/login);
`current_user` is the dependency every data route uses for per-user scoping.
"""
import logging
import secrets

from fastapi import HTTPException, Request, status

from kerbal_copilot.config import settings

log = logging.getLogger(__name__)


def session_uid(request: Request) -> int | None:
    """The signed session's user id, or None when not signed in."""
    uid = request.session.get("uid")
    return int(uid) if uid else None


def current_user(request: Request) -> int:
    """Dependency for every /api route that must only see the caller's data."""
    uid = session_uid(request)
    if uid is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return uid


def session_middleware_kwargs() -> dict:
    """Keyword arguments for starlette's SessionMiddleware."""
    key = settings.secret_key
    if not key:
        key = secrets.token_hex(32)
        log.warning("SECRET_KEY is not set; sessions reset on every restart. "
                    "Add SECRET_KEY=<openssl rand -hex 32> to .env")
    return {
        "secret_key": key,
        "max_age": 30 * 24 * 3600,
        "same_site": "lax",
        "https_only": settings.cookie_secure,
    }
