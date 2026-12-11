"""Kerbal Copilot API + SPA host (phase 0 of MIGRATION.md).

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
from starlette.middleware.sessions import SessionMiddleware

from backend.auth import session_middleware_kwargs, session_uid
from backend.routers import browse, builds, chats, render

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # so the root-level app.py module is importable
    sys.path.insert(0, str(ROOT))

from kerbal_copilot.config import settings  # noqa: E402
from kerbal_copilot.ui.theme import CSS, make_theme  # noqa: E402


def create_api() -> FastAPI:
    api = FastAPI(title="Kerbal Copilot", docs_url="/api/docs")

    api.add_middleware(SessionMiddleware, **session_middleware_kwargs())

    api.include_router(chats.router, prefix="/api")
    api.include_router(builds.router, prefix="/api")
    api.include_router(browse.router, prefix="/api")
    api.include_router(render.router, prefix="/api")

    @api.get("/api/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    @api.get("/api/whoami", tags=["meta"])
    def whoami(request: Request) -> dict:
        uid = session_uid(request)
        return {"user": uid}

    # The legacy UI, unchanged, behind its existing login if configured.
    from app import create_demo  # noqa: E402  (root module, needs ROOT on sys.path)

    demo = create_demo()
    auth = ((settings.app_username, settings.app_password)
            if settings.app_username and settings.app_password else None)
    api.get("/gradio")(
        lambda: RedirectResponse(url="/gradio/", status_code=status.HTTP_307_TEMPORARY_REDIRECT))
    gr.mount_gradio_app(api, demo, path="/gradio", theme=make_theme(), css=CSS,
                        auth=auth)

    # The SPA placeholder (real React build lands in phase 1). Registered last so
    # /api/* and /gradio always win.
    dist = ROOT / "frontend" / "dist"
    if (dist / "index.html").exists():
        api.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return api


app = create_api()
