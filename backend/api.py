"""Kerbal Copilot API + SPA host.

Serves the /api surface, the built React SPA from frontend/dist, and mounts the
existing Gradio UI at /gradio so the old UI keeps working until the SPA reaches
parity. Run locally with:

    uv run uvicorn backend.api:app --port 7860
"""
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import gradio as gr
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from backend.auth import session_middleware_kwargs, session_uid
from backend.routers import auth, browse, builds, chats, keys, render

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # so root-level modules are importable
    sys.path.insert(0, str(ROOT))

from kerbal_copilot.config import settings  # noqa: E402
from kerbal_copilot.storage.user_db import UserDB  # noqa: E402
from kerbal_copilot.ui.theme import CSS, make_theme  # noqa: E402

# §7 of MIGRATION.md: hardening applied to every response
_AUTH_HITS: dict[str, list[float]] = {}
AUTH_RATE_LIMIT = 10  # per minute per IP on /api/auth/*
MUTATING = {"POST", "PATCH", "PUT", "DELETE"}


async def _security_middleware(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not request.url.path.startswith("/gradio"):  # gradio injects inline scripts
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; connect-src 'self'")
    return response


def _trusted_hosts(request: Request) -> set[str]:
    """Hosts whose Origin may mutate /api: this host, the proxy front, and any
    forwarded host the reverse proxy reports."""
    hosts = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    if settings.public_origin:
        hosts.add(urlsplit(settings.public_origin).netloc)
    return {h for h in hosts if h}


async def _auth_guard_middleware(request: Request, call_next) -> Response:
    """Rate limit auth mutations per IP and reject cross-site mutations (§7)."""
    path = request.url.path
    if path.startswith("/api/auth") and request.method == "POST":
        now = time.time()
        ip = request.client.host if request.client else "?"
        recent = [t for t in _AUTH_HITS.get(ip, []) if now - t < 60]
        if len(recent) >= AUTH_RATE_LIMIT:
            return JSONResponse(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                content={"detail": "Too many attempts; wait a minute."})
        recent.append(now)
        _AUTH_HITS[ip] = recent
    elif path.startswith("/api") and request.method in MUTATING:
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc not in _trusted_hosts(request):
            return JSONResponse(status_code=status.HTTP_403_FORBIDDEN,
                                content={"detail": "Cross-origin request rejected"})
    return await call_next(request)


class SPAStaticFiles(StaticFiles):
    """Static files with an index.html fallback for client-side routes.

    Missing files under assets/ still 404 (so a broken build is visible), while
    every other deep link (/signin, /chat/5, ...) serves the SPA entry point.
    StaticFiles signals a miss by raising HTTPException(404), so catch that.
    """

    def __init__(self, directory: Path):
        super().__init__(directory=directory, html=True)

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # StaticFiles raises Starlette's own HTTPException (not FastAPI's), and
            # normpath hands us OS separators (backslashes on Windows) — normalize.
            if exc.status_code == 404 and not path.replace("\\", "/").startswith("assets/"):
                return await super().get_response("index.html", scope)
            raise


def create_api(user_db: UserDB | None = None) -> FastAPI:
    if os.getenv("KC_SPACE_SERVED_BY_GRADIO") == "1":
        # On the HF Space the gradio launch serves THIS app and appends its own
        # routes to it — so the app must be gradio's FastAPI subclass, not a
        # plain FastAPI (launch's ready-check hits gradio's /gradio_api paths).
        from gradio.routes import App as GradioApp

        api = GradioApp()
    else:
        api = FastAPI(title="Kerbal Copilot", docs_url="/api/docs")

    api.add_middleware(SessionMiddleware, **session_middleware_kwargs())
    api.middleware("http")(_auth_guard_middleware)
    api.middleware("http")(_security_middleware)

    # One shared connection for everything that owns user data; routers reach it
    # through request.app.state so tests can inject a temporary database.
    api.state.user_db = user_db if user_db is not None else UserDB()
    from kerbal_copilot.knowledge import KnowledgeBase  # noqa: E402
    from kerbal_copilot.parts.db import PartsDB, ensure_parts_db  # noqa: E402

    api.state.parts_db = PartsDB(ensure_parts_db())
    api.state.kb = KnowledgeBase()

    # Public meta routes: defined before include_router so FastAPI 0.16x's
    # _IncludedRouter wrappers never shadow them with router dependencies.
    @api.get("/api/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    @api.get("/api/whoami", tags=["meta"])
    def whoami(request: Request) -> dict:
        uid = session_uid(request)
        return {"user": uid}

    api.include_router(auth.router, prefix="/api")
    api.include_router(keys.router, prefix="/api")
    api.include_router(chats.router, prefix="/api")
    api.include_router(builds.router, prefix="/api")
    api.include_router(browse.router, prefix="/api")
    api.include_router(render.router, prefix="/api")

    # On the Hugging Face Space the gradio launch itself serves this app (with
    # gradio's pointer page at /), so the extra mounts would only clash with the
    # routes gradio injects into it. KC_NO_GRADIO=1 (small containers) skips only
    # the legacy demo, which is the heaviest import.
    if os.getenv("KC_SPACE_SERVED_BY_GRADIO") != "1" and os.getenv("KC_NO_GRADIO") != "1":
        # The legacy UI, unchanged, behind its existing login if configured.
        from app import create_demo  # noqa: E402  (root module, needs ROOT on sys.path)

        demo = create_demo()
        auth_pair = ((settings.app_username, settings.app_password)
                     if settings.app_username and settings.app_password else None)
        api.get("/gradio")(lambda: RedirectResponse(
            url="/gradio/", status_code=status.HTTP_307_TEMPORARY_REDIRECT))
        gr.mount_gradio_app(api, demo, path="/gradio", theme=make_theme(), css=CSS,
                            auth=auth_pair)

        # The SPA. Registered last so /api/* and /gradio always win; deep links such as
        # /signin fall back to index.html for client-side routing.
        dist = ROOT / "frontend" / "dist"
        if (dist / "index.html").exists():
            api.mount("/", SPAStaticFiles(directory=dist), name="frontend")
    return api


app = create_api()
