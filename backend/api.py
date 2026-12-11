"""Kerbal Copilot API + SPA host (phase 1 of MIGRATION.md).

Serves the /api surface, the built React SPA from frontend/dist, and mounts the
existing Gradio UI at /gradio so the old UI keeps working until the SPA reaches
parity. Run locally with:

    uv run uvicorn backend.api:app --port 7860
"""
import sys
from pathlib import Path

import gradio as gr
from fastapi import FastAPI, Request, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from backend.auth import session_middleware_kwargs, session_uid
from backend.routers import auth, browse, builds, chats, render

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # so the root-level app.py module is importable
    sys.path.insert(0, str(ROOT))

from kerbal_copilot.config import settings  # noqa: E402
from kerbal_copilot.storage.user_db import UserDB  # noqa: E402
from kerbal_copilot.ui.theme import CSS, make_theme  # noqa: E402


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
    api = FastAPI(title="Kerbal Copilot", docs_url="/api/docs")

    api.add_middleware(SessionMiddleware, **session_middleware_kwargs())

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
    api.include_router(chats.router, prefix="/api")
    api.include_router(builds.router, prefix="/api")
    api.include_router(browse.router, prefix="/api")
    api.include_router(render.router, prefix="/api")

    # The legacy UI, unchanged, behind its existing login if configured.
    from app import create_demo  # noqa: E402  (root module, needs ROOT on sys.path)

    demo = create_demo()
    auth_pair = ((settings.app_username, settings.app_password)
                 if settings.app_username and settings.app_password else None)
    api.get("/gradio")(
        lambda: RedirectResponse(url="/gradio/", status_code=status.HTTP_307_TEMPORARY_REDIRECT))
    gr.mount_gradio_app(api, demo, path="/gradio", theme=make_theme(), css=CSS,
                        auth=auth_pair)

    # The SPA. Registered last so /api/* and /gradio always win; deep links such as
    # /signin fall back to index.html for client-side routing.
    dist = ROOT / "frontend" / "dist"
    if (dist / "index.html").exists():
        api.mount("/", SPAStaticFiles(directory=dist), name="frontend")
    return api


app = create_api()
