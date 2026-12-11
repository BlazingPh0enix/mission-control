# Deploying the React app on Render (free tier) — ALTERNATIVE

> Production today is **Netlify** (SPA + `/api` proxy, see `netlify.toml`) in front of
> the **Hugging Face Space** backend (free gradio SDK, `app.py` serving uvicorn) —
> see the README. This file documents a self-contained alternative on Render.

HF Spaces cannot host this app on their free plan as a Docker container: the free
plan's hardware (ZeroGPU) only runs the Gradio SDK, and Docker Spaces need PRO. Render's
free web-service tier
runs Docker containers with SSE streaming and 512 MB RAM — enough for the
FastAPI backend and the built SPA. The service sleeps after 15 min of
inactivity; the first request takes ~50 s to wake up. The database lives on
Turso's free tier, so sleep/restart keeps all data.

## Steps (once)

1. Push this repo to GitHub (done — github.com/BlazingPh0enix/mission-control).
2. In Turso, make sure the database and its auth token exist
   (turso db create …, turso db tokens create …) — the free Starter plan is enough.
3. On render.com → **New → Web Service** → connect the GitHub repo → Render
   detects the Dockerfile → pick it.
4. Environment variables (Render dashboard → Environment):
   - `OPENROUTER_API_KEY` — optional server fallback key
   - `SECRET_KEY` — `openssl rand -hex 32` (required: session cookies)
   - `COOKIE_SECURE` — `1`
   - `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` — from step 2 (required)
   - `HF_TOKEN` / `HF_DATA_REPO` — read token + dataset id (parts.db download)
   - `DATA_DIR` — `/tmp/data`
5. Instance type: **Free**. Deploy.

The Dockerfile builds the SPA (node stage) and runs uvicorn (python stage) —
no other configuration is needed. `/api/*` and the SPA are served on the same
origin, so no CORS is involved; SSE streaming works through Render's proxy.

## Verify

- Open the service URL → sign in → you are redirected to `/settings` to connect
  an OpenRouter key (BYOK) → back to `/chat` → design a rocket.
- The legacy Gradio UI is not deployed on Render (it lives only in the HF Space
  and on local machines).
