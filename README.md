---
title: Kerbal Copilot
emoji: 🚀
colorFrom: indigo
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
short_description: AI rocket-build assistant for modded KSP 1.12
---

# Kerbal Copilot (Mission Control)

An AI build assistant for Kerbal Space Program 1.12. Describe a mission and the copilot
designs a rocket from **your actually-installed (modded) parts**, computes delta-v, TWR and
burn times in deterministic Python, draws the staging, remembers your builds, tracks your
tech tree, and looks up mod updates. It runs on free OpenRouter models.

![Kerbal Copilot](docs/screenshot.png)

The block at the top of this file is the Hugging Face Space configuration (Docker SDK).
The Space builds this Dockerfile and serves the FastAPI backend plus the React SPA on
port 7860.

## Web app (accounts + streaming)

The React app (`frontend/`) replaces the Gradio UI: open accounts with httpOnly session
cookies, multi-chat history, SSE-streamed agent turns, and a parametric 3D ship viewer.
See `MIGRATION.md` for the architecture. The legacy Gradio UI is still mounted at
`/gradio` until the SPA reaches full parity.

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
  annotations and a legend.
- **Streams the chat**: answers arrive token by token with live tool status
  ("Running search_parts…"), so you see what the agent is doing while it works.
- **Remembers you**: profile facts (game mode, unlocked tech nodes, preferences), saved
  builds with flight outcomes, and chat history persist in a local SQLite file or a Turso
  cloud replica.
- **Knows your mods**: CKAN metadata, SpaceDock and GitHub releases are checked so advice
  matches the versions you have installed.

## Architecture

```
app.py                  Gradio UI: streaming chat, model picker, side panel
src/kerbal_copilot/
  agent.py              tool-calling loop, build extraction, self-correction
  llm.py                OpenRouter client: free-model discovery, fallbacks, Groq backup
  models.py             Build / Stage / Part / BuildReport (pydantic)
  tools/                search, delta-v maths, mods, tech tree, web, SVG diagram
  parts/                KSP .cfg parser and the parts database
  storage/user_db.py    builds, profile facts, chat history, usage, HTTP cache
  knowledge.py          keyword search over the knowledge/ notes
  ui/                   theme and dataframe row builders
knowledge/              curated notes: delta-v map, ascent tips, tech tree, mod notes
data/parts.db           the parts database (built by ingest, not committed)
```

The agent only ever uses parts returned by its tools, and all rocket maths happens in
Python (`tools/delta_v.py`): Tsiolkovsky per stage, asparagus staging via
`fires_with_next`, per-stage TWR bodies, and a checker that rejects unrealistic designs.

## Web app (accounts + streaming)

The React app (`frontend/`) replaces the Gradio UI: open accounts with httpOnly session
cookies, multi-chat history, SSE-streamed agent turns, and a parametric 3D ship viewer.
See `MIGRATION.md` for the architecture. The legacy Gradio UI is still mounted at
`/gradio` until the SPA reaches full parity.

### Running locally

```bash
uv sync --extra dev
cp .env.example .env   # then fill in OPENROUTER_API_KEY (and SECRET_KEY)
npm --prefix frontend install
npm --prefix frontend run build   # emits frontend/dist, served by the backend
uv run uvicorn backend.api:app --port 7860   # SPA at /, legacy UI at /gradio
```

Frontend development: `npm --prefix frontend run dev` starts Vite on :5173 with `/api`
proxied to :7860.

### Deployment notes

- The Space needs `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` — its filesystem is
  ephemeral, so accounts and chats live in the Turso free-tier replica (§6 of
  `MIGRATION.md`).
- `SECRET_KEY` signs session cookies; `COOKIE_SECURE=1` on the Space (HTTPS).
- The legacy Gradio UI disappears once SPA parity is confirmed (phase 8).

Secrets go in `.env`. Never commit `.env` or anything from GameData.

| Variable | Required | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | yes | model access (free models are used first) |
| `SECRET_KEY` | yes for the web app | signs session cookies (`openssl rand -hex 32`) |
| `GROQ_API_KEY` | no | backup provider if OpenRouter fails |
| `TAVILY_API_KEY` | no | enables the web_search / fetch_page tools |
| `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` | no (required on the Space) | cloud replica of user data |
| `HF_TOKEN` / `HF_DATA_REPO` | no | uploading/downloading `parts.db` |
| `APP_USERNAME` / `APP_PASSWORD` | no | seeds the admin account for the legacy UI |
| `COOKIE_SECURE` | no | set 1 behind HTTPS (the Space) |

## Commands

All commands run from the repo root.

| Command | Where | What it does |
|---|---|---|
| `uv run kerbal-copilot ingest --ksp "<KSP folder>" --upload` | Gaming PC | Parses `ModuleManager.ConfigCache` and builds `data/parts.db` (launch KSP once first), then uploads it |
| `uv run kerbal-copilot pull-data` | Laptop / Space | Downloads the latest `parts.db` |
| `uv run kerbal-copilot search "vacuum engine" --role engine` | Anywhere | Searches parts |
| `uv run kerbal-copilot ask "Design a Mun flyby rocket"` | Anywhere | One agent turn in the terminal |
| `uv run kerbal-copilot migrate` | Anywhere | Creates the accounts schema and backfills the admin (idempotent) |
| `uv run python app.py` | Anywhere | Legacy Gradio UI on http://localhost:7860/gradio |
| `uv run uvicorn backend.api:app --port 7860` | Anywhere | The new web app on http://localhost:7860 |
| `uv run pytest -q` and `uv run ruff check .` | Anywhere | Tests and lint (CI runs these) |

### The parts database

Your modded install is far too large to describe to a model, so it is distilled offline:
on the gaming PC, `ingest` parses the `ModuleManager.ConfigCache` (patches applied),
extracts every part's mass, cost, resources, engine stats, tech node and mod, plus the
CKAN mod list, into a SQLite file. That file is uploaded to a private Hugging Face
dataset repo; the laptop and the Space pull it with `pull-data`. The agent sees only
compact search results.

### Model chain

At startup the app asks OpenRouter for the live list of free models that support tool
calling, tries up to four of them per turn, then the configured paid models, then Groq
as a final backup. A daily request budget (default 45, under OpenRouter's 50/day free
cap) is enforced for the shared key; the model picker in the composer can pin any
specific model for a turn.

## Deploy

Pushing to `main` runs the tests (ruff + pytest). The Hugging Face Space builds from
this Dockerfile (Docker SDK): node builds the SPA, uv installs the Python backend, and
uvicorn serves everything on port 7860. The Space needs the `OPENROUTER_API_KEY`,
`SECRET_KEY`, `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` (required there — the
filesystem is ephemeral), `COOKIE_SECURE=1`, `HF_TOKEN`, and `HF_DATA_REPO`
(`HF_SPACE` no longer applies — the Dockerfile deploys itself).

## Development

- `uv run pytest -q` — the suite covers the agent loop (with a scripted fake model),
  delta-v maths, the cfg parser, the parts db, mods, knowledge, tables and the diagram.
- `uv run ruff check .` — line length 100, rules E/F/W/I/B/UP.
- The app builds its Gradio UI at import time, so a quick boot test
  (`uv run python app.py`, then load http://localhost:7860) catches UI-construction
  errors that pytest cannot.
- `docs/screenshot.png` and `docs/screenshot_parts.png` show the current UI.

## Troubleshooting

- **"parts.db isn't in data/ ..."** — run `ingest --upload` on the gaming PC, then
  `pull-data` where you use the app.
- **Empty part search** — the ingest cache was written before your latest GameData
  changes; launch KSP once and re-run ingest.
- **"All models failed"** — check `OPENROUTER_API_KEY`, your daily budget, and that at
  least one free tool-capable model is live; a `GROQ_API_KEY` gives you a fallback.
- **Login prompt at the app URL** — `APP_USERNAME`/`APP_PASSWORD` are set in `.env`;
  any browser session can log in with them.
