# Kerbal Copilot

**Live: [kerbal-copilot.netlify.app](https://kerbal-copilot.netlify.app)**
· React SPA + FastAPI · bring your own OpenRouter key

An AI build assistant for **modded Kerbal Space Program 1.12**. Describe a mission and
the copilot designs a rocket from *your actually-installed parts*, then computes Δv, TWR
and burn times in deterministic Python, draws the staging in 2D and 3D, remembers your
builds and tech tree, and checks your mod versions.

The service is free to run because every account brings its own
[OpenRouter](https://openrouter.ai/settings/keys) key (your key, your quota, stored
encrypted). Accounts without credits use free models; accounts with credits get a short
list of cheap, accurate models.

---

## Quick start (local)

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+, a parts database
(see below), and an OpenRouter key.

```bash
git clone https://github.com/BlazingPh0enix/mission-control
cd mission-control

# 1. Python deps (dev tools + Turso driver for the cloud DB)
uv sync --extra dev --extra turso

# 2. Configuration
cp .env.example .env        # then edit .env — see the table below
#    minimum: OPENROUTER_API_KEY=sk-or-v1-…   SECRET_KEY=$(openssl rand -hex 32)

# 3. Parts database (needed once, from the gaming PC that runs KSP)
uv run kerbal-copilot ingest --ksp "D:/KSP" --upload   # builds + uploads data/parts.db
uv run kerbal-copilot pull-data                        # or: pull it where you work

# 4. Build the SPA (the backend serves frontend/dist)
npm --prefix frontend install
npm --prefix frontend run build

# 5. Accounts schema, then run
uv run kerbal-copilot migrate
uv run python app.py
```

Open **http://localhost:7860**, sign up, paste your OpenRouter key on the setup page, and
describe a mission. The legacy Gradio UI is still available at `/gradio`.

If `uv sync` ever leaves libsql broken after switching extras, run
`uv sync --extra dev --extra turso --reinstall-package libsql`.

### Frontend development

```bash
npm --prefix frontend run dev     # Vite on :5173, /api proxied to :7860
```

Run the backend (`uv run python app.py`) in a second terminal. `npm run build` produces
`frontend/dist`, which the backend mounts at `/`.

---

## Configuration

Everything lives in `.env` (never commit it). Values in **bold** are required.

| Variable | Purpose |
|---|---|
| **`OPENROUTER_API_KEY`** | Server fallback key — only the admin account uses it |
| **`SECRET_KEY`** | Signs session cookies *and* encrypts stored user keys (`openssl rand -hex 32`). Changing it invalidates sessions and saved keys |
| `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` | Cloud replica of accounts/chats (recommended; without it data lives in `data/user.db`) |
| `HF_TOKEN` / `HF_DATA_REPO` | Read credentials for the private `parts.db` artifact repo |
| `APP_USERNAME` / `APP_PASSWORD` | Seeds the admin account (and the legacy `/gradio` login) |
| `PUBLIC_ORIGIN` | Public HTTPS origin when behind a proxy, e.g. `https://kerbal-copilot.netlify.app` |
| `COOKIE_SECURE` | `1` behind HTTPS, off for local HTTP |
| `GROQ_API_KEY` | Optional backup provider |
| `TAVILY_API_KEY` | Enables the `web_search` / `fetch_page` tools |
| `DATA_DIR` | Where SQLite files live (default `data/`) |
| `KC_NO_GRADIO` | `1` skips the legacy Gradio demo (small containers) |

### Accounts and models

Sign-up asks whether the account has OpenRouter credits:

- **No credits** — only free (`:free`) models are listed and tried; paid fallbacks are
  never used, so a turn can't cost money.
- **Has credits** — the picker shows a short curated list of cheap, tool-capable models
  (`google/gemini-2.5-flash-lite`, `deepseek/deepseek-v4-flash`, `openai/gpt-oss-20b`,
  `google/gemma-4-26b-a4b-it`), and the default chain prefers them. The tier can be
  switched later on the **Keys** page.

Keys are validated against OpenRouter, then encrypted at rest (Fernet, key derived from
`SECRET_KEY`). The composer shows spend from your own key, not a fake shared quota.

---

## The parts database

Your modded install is far too large to describe to a model, so it is distilled offline.
On the gaming PC, `ingest` parses `ModuleManager.ConfigCache` (with patches applied) into
SQLite: every part's mass, cost, resources, engine stats, tech node and mod, plus the
CKAN mod list. The file is uploaded to a private artifact repo; other machines and the
server pull it with `pull-data`. The agent only ever sees compact search results.

Launch KSP once after changing mods — the cache is written at game start.

---

## Architecture

```
frontend/                React 18 + Vite + TypeScript SPA (Tailwind 4, TanStack Query,
                         React Three Fiber, zustand, motion)
backend/
  api.py                 create_api(): /api routers, security middleware, SPA static,
                         legacy Gradio at /gradio
  auth.py / crypto.py    signed httpOnly session cookies, Fernet key encryption
  routers/               auth, chats (SSE), keys (BYOK), builds, browse, render
  migrate.py             schema + admin account, idempotent, backs up before migrating
src/kerbal_copilot/
  agent.py               tool-calling loop, build extraction, one self-correction round
  llm.py                 OpenRouter client: free discovery, curated list, fallbacks,
                         per-request user key, Groq backup
  tools/                 search, delta-v maths, mods, tech tree, web, SVG diagram
  parts/                 KSP .cfg parser + parts DB
  storage/user_db.py     accounts, chats, builds, facts (SQLite or Turso replica)
  knowledge.py           FTS5 search over knowledge/
knowledge/               delta-v map, ascent tips, tech tree, mod notes
```

Streaming turns are SSE over POST. The agent runs in a worker thread; a `result` event
carries the final text plus the validated `Build` JSON, which the viewer renders.

---

## Commands

| Command | What it does |
|---|---|
| `uv run kerbal-copilot ingest --ksp "<KSP folder>" [--upload]` | Parse GameData → `data/parts.db` (and upload) |
| `uv run kerbal-copilot pull-data` | Download the latest `parts.db` |
| `uv run kerbal-copilot search "vacuum engine" --role engine` | Query parts from the CLI |
| `uv run kerbal-copilot ask "Design a Mun flyby"` | One agent turn in the terminal |
| `uv run kerbal-copilot migrate` | Create/upgrade the accounts schema |
| `uv run pytest -q` | Test suite |
| `uv run ruff check .` | Lint (line 100; E/F/W/I/B/UP) |
| `npm --prefix frontend run build` | Production SPA build |

---

## Deployment (maintainers)

- **Frontend**: Netlify. `netlify.toml` builds `frontend/` and proxies `/api/*` to the
  backend so the browser stays on one origin (cookies + SSE). The same redirect is copied
  into the build by `frontend/public/netlify.toml` — keep both in sync.
- **Backend**: a container from this repo's `Dockerfile` (node stage builds the SPA, uv
  installs Python, uvicorn serves :7860). The reference deployment is Northflank's free
  Sandbox (`nf-compute-20`, `KC_NO_GRADIO=1`); see `DEPLOY-NORTHFLANK.md`.
- **Data**: Turso free tier (`data/user-replica.db` locally, synced to the cloud).

Pushing to `main` rebuilds the backend; redeploy the SPA after frontend changes.

---

## Troubleshooting

- **`parts.db` missing** — run `ingest --upload` on the gaming PC, then `pull-data`.
- **Empty part search** — the cache predates your mods; start KSP once and re-ingest.
- **"All models failed"** — check the key on the Keys page and the free-model list;
  free models occasionally rate-limit. Credited accounts can pin a paid model in the
  composer.
- **402 when sending** — the account has no OpenRouter key yet; add one under Keys.
- **Port 7860 busy** — another server is running; stop it (or set `PORT`).
