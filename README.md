---
title: Kerbal Copilot
emoji: 🚀
colorFrom: indigo
colorTo: gray
sdk: gradio
sdk_version: 6.31.0
python_version: "3.12"
app_file: app.py
pinned: false
short_description: AI rocket-build assistant for modded KSP 1.12
---

# Kerbal Copilot (Mission Control)

**Live app: [kerbal-copilot.netlify.app](https://kerbal-copilot.netlify.app)**

An AI build assistant for Kerbal Space Program 1.12. Describe a mission and the copilot
designs a rocket from **your actually-installed (modded) parts**, computes delta-v, TWR and
burn times in deterministic Python, draws the staging, remembers your builds, tracks your
tech tree, and looks up mod updates.

![Kerbal Copilot](docs/screenshot.png)

## Bring your own key (BYOK)

The service is free and stays free because **every account pays its own way**: you sign
up, paste an [OpenRouter API key](https://openrouter.ai/settings/keys) on the settings
page (free tier is enough — the copilot prefers `:free` models), and every chat turn is
billed to *your* key. Keys are validated against OpenRouter, then stored encrypted
(Fernet, derived from `SECRET_KEY`). The seeded admin account alone may use the server's
shared key from `.env`.

## What it does

- **Designs rockets** with a tool-calling agent: it searches your part database by role,
  size, mod and tech level, then stages real parts — it never invents part names and never
  does the maths itself.
- **Checks every design**: each reply must end with a `Build` JSON block, which is
  auto-evaluated (per-stage Δv, TWR, burn time) and sent back for one self-correction
  round if the checker flags it (wrong Δv margin, launch TWR out of range, stage that
  burns dry before separation, ...).
- **Draws the staging**: the side panel renders the stack as an SVG diagram — payload,
  radial boosters with struts, decoupler rings, nozzles, chutes — with per-stage Δv/TWR
  annotations and a legend, plus a parametric 3D viewer.
- **Streams the chat**: answers arrive token by token with live tool status
  ("Running search_parts…"), so you see what the agent is doing while it works.
- **Remembers you**: profile facts (game mode, unlocked tech nodes, preferences), saved
  builds with flight outcomes, and chat history persist in a Turso cloud replica (or a
  local SQLite file).
- **Knows your mods**: CKAN metadata, SpaceDock and GitHub releases are checked so advice
  matches the versions you have installed.

## Web app

The React app (`frontend/`) is the main UI: open sign-up, httpOnly session cookies,
multi-chat history, SSE-streamed agent turns, a 3D ship viewer, and light/dark/system
theming. The legacy Gradio UI still exists in the repo and runs locally (and inside the
Hugging Face Space) at `/gradio`.

### Architecture

```
netlify.toml            Netlify: SPA build config + /api/* proxy → the backend
frontend/               React + Vite + TS SPA (TanStack Query, R3F, Tailwind 4)
Dockerfile              Backend container: node builds the SPA, uv installs Python,
                        uvicorn serves everything on :7860 (runs on Northflank)
backend/
  api.py                create_api(): /api routers, security middleware, SPA static,
                        optional gradio mount at /gradio
  auth.py, crypto.py    sessions (argon2 + itsdangerous cookies), key encryption
  routers/              auth, chats (SSE), keys (BYOK), builds, browse, render
src/kerbal_copilot/
  agent.py              tool-calling loop, build extraction, self-correction
  llm.py                OpenRouter client: free-model discovery, fallbacks, Groq backup;
                        per-request api_key (BYOK) with its own client + no shared budget
  tools/                search, delta-v maths, mods, tech tree, web, SVG diagram
  parts/                KSP .cfg parser and the parts database
  storage/user_db.py    accounts, chats, builds, facts — SQLite or Turso replica
knowledge/              curated notes: delta-v map, ascent tips, tech tree, mod notes
```

The parts database is distilled offline: on the gaming PC, `ingest` parses the
`ModuleManager.ConfigCache` (patches applied) into `data/parts.db`, which is uploaded to a
**private** Hugging Face dataset repo; other machines (and containers) pull it with
`pull-data`. The agent sees only compact search results.

### Running locally

```bash
uv sync --extra dev --extra turso
cp .env.example .env   # then fill in OPENROUTER_API_KEY, SECRET_KEY, (TURSO_*)
npm --prefix frontend install
npm --prefix frontend run build   # emits frontend/dist, served by the backend
uv run uvicorn backend.api:app --port 7860   # SPA at /, legacy UI at /gradio
```

`uv run python app.py` also serves the full stack. Frontend development:
`npm --prefix frontend run dev` starts Vite on :5173 with `/api` proxied to :7860.

## Deployment

| Piece | Where | Notes |
|---|---|---|
| SPA + `/api` proxy | Netlify — [kerbal-copilot.netlify.app](https://kerbal-copilot.netlify.app) | `netlify.toml` builds `frontend/` and proxies `/api/*` to the backend, so the browser stays on one origin (cookies + SSE work) |
| FastAPI backend | Northflank service `kerbal-copilot-api` (project `kerbal-copilot`) | built from this repo's Dockerfile on every push to `main`; plan `nf-compute-20` (0.2 vCPU / 512 MB, inside the free Sandbox) |
| User data | Turso free tier | embedded replica at `data/user-replica.db`; survives restarts |

### Northflank backend

The service builds the Dockerfile from GitHub (no registry needed). Environment:

- `SECRET_KEY` — session cookies + BYOK key encryption
- `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` — cloud replica of user data
- `HF_TOKEN` / `HF_DATA_REPO` — read token + dataset id (`parts.db` download)
- `OPENROUTER_API_KEY` — server fallback key (admin account only)
- `APP_USERNAME` / `APP_PASSWORD` — seeds the admin account
- `COOKIE_SECURE=1`, `PUBLIC_ORIGIN=https://kerbal-copilot.netlify.app`
- `KC_NO_GRADIO=1` — skips the legacy Gradio demo (the heaviest import), which keeps
  the container comfortably inside 512 MB; the SPA and `/api` are still served

Pushing to `main` rebuilds and redeploys the service automatically. The live URL is
`https://http--kerbal-copilot-api--yws2rqg2dyx5.code.run` (also a working front door —
it serves the SPA too). Details and setup from scratch: `DEPLOY-NORTHFLANK.md`.

### Netlify

`netlify.toml` in the repo root is the build config (base `frontend/`, publish `dist`);
`frontend/public/netlify.toml` ships the redirect rules inside the built site — keep the
`/api/*` target in both files in sync. The SPA is redeployed after each frontend change
(or from `frontend/dist` as a static deploy).

### Hugging Face Space (paused)

The Space `TheMaskedOne/kerbal-copilot` runs the same backend via the gradio SDK
(`app.py` calls `demo.launch(_app=…)` with the API as the base ASGI app, pointer page at
`/`). It is currently **paused** — `uv run python deploy_space.py` (needs
`HF_WRITE_TOKEN`) re-pushes the app and un-pauses it. Docker Spaces need a PRO
subscription, which is why the free path uses the gradio SDK.

Local `.env` variables:

| Variable | Required | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | yes | server fallback key (admin account only) |
| `SECRET_KEY` | yes for the web app | signs session cookies and the BYOK key encryption (`openssl rand -hex 32`) |
| `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` | recommended | cloud replica of user data |
| `HF_TOKEN` / `HF_DATA_REPO` | no | downloading `parts.db` |
| `HF_WRITE_TOKEN` | for deploy_space.py | pushing the HF Space |
| `GROQ_API_KEY` | no | backup provider if OpenRouter fails |
| `TAVILY_API_KEY` | no | enables the web_search / fetch_page tools |
| `APP_USERNAME` / `APP_PASSWORD` | no | seeds the admin account |
| `COOKIE_SECURE` | no | set 1 behind HTTPS |

Never commit `.env` or anything from GameData.

## Commands

All commands run from the repo root.

| Command | Where | What it does |
|---|---|---|
| `uv run kerbal-copilot ingest --ksp "<KSP folder>" --upload` | Gaming PC | Parses `ModuleManager.ConfigCache` and builds `data/parts.db` (launch KSP once first), then uploads it |
| `uv run kerbal-copilot pull-data` | Laptop / containers | Downloads the latest `parts.db` |
| `uv run kerbal-copilot search "vacuum engine" --role engine` | Anywhere | Searches parts |
| `uv run kerbal-copilot ask "Design a Mun flyby rocket"` | Anywhere | One agent turn in the terminal |
| `uv run kerbal-copilot migrate` | Anywhere | Creates the accounts schema and backfills the admin (idempotent, remote with Turso) |
| `git push` | Repo | Rebuilds and redeploys the Northflank backend |
| `uv run python app.py` | Anywhere | The full web app on http://localhost:7860 (SPA + legacy UI) |
| `uv run uvicorn backend.api:app --port 7860` | Anywhere | Same, without building the legacy demo |
| `uv run python deploy_space.py` | Wherever | Pushes the app to the (paused) HF Space |
| `uv run pytest -q` and `uv run ruff check .` | Anywhere | Tests and lint |

### Model chain

At startup the app asks OpenRouter for the live list of free models that support tool
calling, tries up to four of them per turn, then the configured paid models, then Groq
as a final backup. The shared server key enforces a daily request budget; BYOK users'
own keys have no such budget here — their quota is managed by OpenRouter (shown on the
settings page). The model picker in the composer can pin any specific model for a turn.

## Development

- `uv run pytest -q` — the suite covers the agent loop (with a scripted fake model),
  the API (auth, chats, BYOK keys), delta-v maths, the cfg parser, the parts db, mods,
  knowledge, tables and the diagram.
- `uv run ruff check .` — line length 100, rules E/F/W/I/B/UP.
- The app builds its UI at import time, so a quick boot test
  (`uv run python app.py`, then load http://localhost:7860) catches UI-construction
  errors that pytest cannot.

## Troubleshooting

- **"parts.db isn't in data/ ..."** — run `ingest --upload` on the gaming PC, then
  `pull-data` where you use the app.
- **Empty part search** — the ingest cache was written before your latest GameData
  changes; launch KSP once and re-run ingest.
- **"All models failed"** — check your OpenRouter key on the settings page, the daily
  budget, and that at least one free tool-capable model is live.
- **402 on send in the chat** — your account has no OpenRouter key yet; add one under
  the 🔑 Keys page.
- **Login prompt at a backend URL** — the legacy `/gradio` UI (local builds) uses
  `APP_USERNAME`/`APP_PASSWORD` from `.env`; the SPA has its own open sign-up.
