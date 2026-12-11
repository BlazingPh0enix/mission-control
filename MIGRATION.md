# Kerbal Copilot — Gradio → React Migration Guide

This guide covers replacing the Gradio UI with a proper web frontend: a React SPA with
real accounts (sign-up/login), a multi-chat interface with history, and a parametric 3D
ship renderer. The Python core (agent, tools, delta-v, parts DB) is kept unchanged.

Decisions locked in (2026-12):

| Decision | Choice |
|---|---|
| Frontend stack | **React + Vite + TypeScript** (new `frontend/` directory) |
| Ship renderer | **Parametric 3D** via React Three Fiber (procedural geometry from part data) |
| Accounts | **Open sign-up**, argon2-hashed passwords, **httpOnly session cookies** |
| Deployment | **Hugging Face Space, Docker SDK** (single container: FastAPI + built SPA) |
| Gradio | **Built alongside at `/gradio`**, removed in a final commit once the SPA reaches parity |

---

## 1. Target architecture

```
┌────────────────────────── one process (HF Space / local) ─────────────────────────┐
│  FastAPI (backend/api.py)                                                          │
│  ├── /api/auth/*        sign-up, login, logout, me            (session cookie)     │
│  ├── /api/chats/*       list / create / rename / delete chats                      │
│  ├── /api/chat/{id}/stream   POST + SSE: streamed agent turn, tool status events   │
│  ├── /api/builds/*      save / list / load / outcome (per user)                    │
│  ├── /api/parts         search (tab)          ├── /api/mods        (tab)          │
│  ├── /api/profile       get/set facts         ├── /api/models      (picker)       │
│  ├── /api/render/{build_id}  part geometry JSON for the 3D viewer                  │
│  ├── /gradio            old UI during migration, deleted at the end                │
│  └── app.frontend("frontend/dist")   ← built React SPA (any non-API route)         │
│                                                                                     │
│  Reused unchanged: agent.py (stream_run), llm.py, tools/*, parts/*, models.py,      │
│  knowledge.py, config.py — UserDB gains a users table and per-user scoping.        │
└─────────────────────────────────────────────────────────────────────────────────────┘

frontend/ (React 19 + Vite + TypeScript, built to frontend/dist)
  src/pages/        Landing, SignIn, SignUp, Chat (app shell), Settings
  src/components/   ChatSidebar, ChatMessages, Composer, PartSearch, BuildsPanel,
                    ProfilePanel, ShipViewer (R3F canvas)
  src/lib/          api client (fetch + credentials), SSE reader, markdown renderer
```

### Why these choices

- **SSE over POST, not WebSockets**: the agent turn is one-way (server → client token +
  status events). FastAPI ships `EventSourceResponse` for exactly this (LLM chat is the
  canonical use case); no bidirectional socket is needed, reconnect/proxy behavior is
  simpler, and it works through the Space's proxying.
- **httpOnly session cookie, not JWT-in-localStorage**: the SPA is a browser app served
  by the same origin; a signed, httpOnly, SameSite=Lax cookie (Starlette
  `SessionMiddleware`) avoids exposing tokens to JS (XSS-safe) and needs no refresh-token
  machinery. The streaming endpoint is `fetch(...)`-driven (EventSource can't send
  POST/credentials cleanly), so the cookie rides along automatically.
- **Docker SDK on the Space**: FastAPI + a built SPA is outside Gradio's SDK; Docker
  Spaces run any container, and the app must listen on port **7860** (Spaces requirement).

---

## 2. Technology list (what gets installed)

### Python (add to `pyproject.toml` dependencies)

| Package | Purpose | Notes |
|---|---|---|
| `fastapi>=0.129` | API, `app.frontend()` static serving, SSE | `EventSourceResponse` for streaming |
| `uvicorn[standard]` | ASGI server (replaces `gr.launch()` in prod) | |
| `pwdlib[argon2]` | password hashing | FastAPI docs' current recommendation |
| `itsdangerous` | signed session cookies (starlette middleware dep) | |
| `email-validator` | email field validation on sign-up | |

Removed at the end: `gradio==6.31.0` (and the ZeroGPU placeholder in `app.py`).

### Frontend (`frontend/package.json`)

| Package | Purpose |
|---|---|
| `react`, `react-dom`, `react-router` | app shell, routing (Landing / SignIn / SignUp / Chat / Settings) |
| `@tanstack/react-query` | server-state (chats, builds, parts, profile) with caching + invalidation |
| `zustand` | light client state (current chat id, streaming buffer) |
| `@react-three/fiber`, `three`, `@react-three/drei` | parametric ship viewer (OrbitControls, stage highlighting, Html labels) |
| `react-markdown` + `remark-gfm` + `shiki` or `highlight.js` | assistant markdown (tables, ```json blocks) |
| `tailwindcss` v4 + existing `ui/theme.py` palette translated to a Tailwind theme | styling parity with current look |
| `vite`, `typescript`, `@types/react` | build tooling |

No build step is added to Python; `npm run build` emits `frontend/dist` which FastAPI
serves. In dev, Vite's dev server proxies `/api/*` to uvicorn (no CORS needed).

---

## 3. Backend design

### 3.1 New files

```
backend/
  api.py          FastAPI app: routers, static frontend mounting, /gradio mount
  auth.py         sign-up/login/logout, session middleware, current_user dependency
  routers/
    chats.py      chat CRUD + streaming endpoint
    builds.py     save/load/list/outcome
    browse.py     parts search, mods, profile facts, model picker options
    render.py     part-geometry JSON for the 3D viewer
  migrate.py      one-shot: create tables, backfill the existing single-user data
```

`kerbal_copilot/agent.py`, `llm.py`, `tools/*`, `parts/*`, `models.py`, `knowledge.py`,
`config.py` stay as-is — the API layer only re-plumbs what Gradio called.

### 3.2 Database schema changes (`storage/user_db.py` + `migrate.py`)

```sql
-- new tables
CREATE TABLE users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  email TEXT UNIQUE,
  password_hash TEXT NOT NULL,          -- argon2id via pwdlib
  is_admin INTEGER DEFAULT 0,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
-- existing tables gain an owner column (backfill: owner = 1, the migrated single user)
ALTER TABLE builds   ADD COLUMN user_id INTEGER REFERENCES users(id);
ALTER TABLE facts    ADD COLUMN user_id INTEGER REFERENCES users(id);
ALTER TABLE messages ADD COLUMN user_id INTEGER REFERENCES users(id);
ALTER TABLE usage    ADD COLUMN user_id INTEGER REFERENCES users(id);
-- chats are the missing concept (today "history" is one flat thread):
CREATE TABLE chats (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id),
  title TEXT DEFAULT 'New design',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT
);
-- per-chat messages replace the flat messages table
CREATE TABLE chat_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role TEXT CHECK (role IN ('user','assistant')),
  content TEXT,                          -- assistant text (final) or user text
  build_json TEXT, report_json TEXT      -- attached build when the turn produced one
);
```

`UserDB` methods gain a `user_id` argument (queries add `WHERE user_id = ?`). The daily
request budget becomes **per user**; the model fallback chain stays global.

### 3.3 Auth flow (backend/auth.py)

1. `POST /api/auth/signup` — validate username (3–32, unique), email (optional),
   password (≥ 8). Hash with `pwdlib`; insert; create session immediately.
2. `POST /api/auth/login` — verify hash; `request.session["uid"] = user.id`.
3. `SessionMiddleware(secret_key=settings.secret_key, max_age=30d, same_site="lax",
   https_only=True)` — new `SECRET_KEY` in `.env` (generate once: `openssl rand -hex 32`;
   falls back to a per-boot random key with a warning if unset — sessions then reset on
   restart, acceptable locally).
4. `current_user` dependency: read `session["uid"]`, 401 if absent; every `/api/*` route
   depends on it. The Gradio mount at `/gradio` keeps the old shared login until removal.

### 3.4 Streaming endpoint (the heart of the migration)

`POST /api/chats/{chat_id}/stream` → `EventSourceResponse`:

```python
@app.post("/api/chats/{chat_id}/stream", response_class=EventSourceResponse)
async def chat_stream(chat_id: int, body: ChatIn, user=Depends(current_user)):
    async def gen():
        history = user_db.chat_history(user.id, chat_id)
        for ev in agent.stream_run(body.message, history, model=body.model):
            if ev["type"] == "delta":
                yield ServerSentEvent(data=ev["text"], event="delta")
            elif ev["type"] == "status":
                yield ServerSentEvent(data=ev["text"], event="status")
            else:  # result: persist turn, then push final payload
                text, build, report = ev["value"]
                msg_id = user_db.add_chat_message(user.id, chat_id, "assistant", text,
                                                  build, report)
                yield ServerSentEvent(json.dumps({
                    "text": text, "build": build, "report": report, "quota": ...,
                }, default=str), event="result")
        yield ServerSentEvent(raw_data="[DONE]", event="done")
    return EventSourceResponse(gen())
```

Notes:
- `agent.stream_run` is a sync generator; wrap with `anyio.to_thread.run_sync` iteration
  or iterate in a thread-pumped queue (the guide's reference code uses a small
  `async def _pump(sync_gen)` helper so uvicorn never blocks).
- The user's message is persisted **before** the stream starts (chat title set from the
  first message, truncated to ~48 chars).
- `model=None` when the picker says "auto"; the per-user quota check happens inside the
  agent as today.

### 3.5 Render endpoint (data for the 3D viewer)

`GET /api/render/{build_id}` (and the same payload inline on the `result` SSE event)
returns the geometry contract the viewer needs, derived from `Build` + `PartsDB`:

```json
{
  "name": "Tiny hopper", "mission": "suborbital hop",
  "total_dv": 1865.0, "launch_twr": 4.05,
  "stages": [
    {"label": "Boost", "dv_vac": 1865.0, "twr": 4.05, "burn_s": 30.0, "stack": [
       {"name": "Decoupler_1", "role": "decoupler", "size": "size1",
        "height_m": 0.28, "diameter_m": 1.25, "mass_t": 0.04, "qty": 1,
        "placement": "stack", "fuel_t": 0.0, "title": "TD-12 Decoupler"}
    ]}
  ]
}
```

Diameter comes from `part.size` (bulkhead profile → metres), length estimated per role
from mass/resources (same heuristics `tools/diagram.py` already uses, expressed in
metres). The viewer renders **this JSON**, so the backend never ships 3D code.

---

## 4. Frontend design

### 4.1 Chat experience (replaces the single-thread Chatbot)

- **Left sidebar**: chat list (title, last activity), new chat button, rename/delete,
  user card (avatar initials, quota) + logout at the bottom.
- **Main column**: messages with markdown rendering (tables for stage stats survive);
  streaming tokens append to the open assistant bubble; a slim status chip
  ("🛠 Running search_parts…") shows tool activity; `result` swaps the streamed text for
  the final text and, if a build arrived, switches the right panel to the 3D viewer.
- **Composer**: textarea (Enter sends, Shift+Enter newline), model picker (from
  `/api/models`, prices shown like today), quick-start mission dropdown.
- **Right panel** (tabs, like today): Ship (3D viewer), Saved builds, Parts, Mods,
  Profile.

### 4.2 ShipViewer — parametric 3D (React Three Fiber)

- One `<Canvas>`; each stage group rendered bottom-up exactly like `diagram.py` orders
  them (payload first → bottom engine last).
- Geometry per role: tanks = **cylinders** (diameter from `size`, length from fuel
  volume), engines = **cylinder throat + cone bell** (or `LatheGeometry` for a nicer
  bell), pods = **cone**, decouplers = **thin cylinder ring**, chutes = **small
  hemisphere + line**, radial parts = clones offset ±(core radius + part radius) with a
  strut **cylinder** between part and core.
- Materials: MeshStandardMaterial, translucent fills matching the existing palette
  (tank emerald `#10b981`, engine orange `#f97316`, pod indigo `#6366f1`,
  decoupler violet `#a855f7`, chute yellow `#eab308`).
- Interactions from `@react-three/drei`: `OrbitControls` (orbit/zoom), hover highlight
  (emissive boost) + `<Html>` tooltip with part title/internal name, click → select part
  → stats card. `Exploded` toggle separates stage groups vertically; per-stage
  visibility toggles; "Spin" toggle for a slow turntable.
- Lighting: one directional + ambient; a ground grid gives scale. No textures needed.

### 4.3 State & data flow

- React Query for list/CRUD endpoints (`/api/chats`, `/api/builds`, `/api/parts`,
  `/api/profile`, `/api/models`), Zustand for the streaming buffer and selected chat.
- Streaming via `fetch(POST)` + `response.body.getReader()` parsing the SSE wire format
  (EventSource can't POST); a tiny `sse.ts` util feeds callbacks into the store.
- 401 anywhere → redirect to `/signin` (React Router loader guard).

---

## 5. Deployment (HF Space, Docker SDK)

1. `README.md` front-matter: `sdk: docker`, remove `sdk_version`/`app_file`; add
   `app_port: 7860`.
2. Multi-stage `Dockerfile`:
   - stage 1: `node:22` → `cd frontend && npm ci && npm run build` → copy `dist/` out;
   - stage 2: `python:3.12-slim` + `uv sync`; copy app + `frontend/dist`;
     `CMD uvicorn backend.api:app --host 0.0.0.0 --port 7860`.
3. Files that must **not** be uploaded change in `ci.yml`: add `frontend/dist/`,
   `backend/`, `Dockerfile`; drop the plain "upload to Space" job (Space now builds from
   Dockerfile) — CI keeps running tests + ruff on every push.
4. Secrets: existing `OPENROUTER_API_KEY` etc. stay as Space secrets; add `SECRET_KEY`.
   `parts.db` continues arriving via `ensure_parts_db()` download inside the container.
   `TURSO_*` becomes effectively required (container filesystem resets on restart);
   local runs still use SQLite.
5. ZeroGPU placeholder and `spaces` import are deleted with Gradio.

---

## 6. Migration plan (phased, each phase = tested + committed)

| Phase | Deliverable | Notes |
|---|---|---|
| 0 | `backend/` skeleton + FastAPI serving `frontend/dist` placeholder + `/gradio` still works | session middleware, `migrate.py` run against `data/user.db` |
| 1 | Auth: sign-up, login, logout, `/api/auth/me` + frontend SignIn/SignUp pages | argon2 hashing; e2e via Playwright |
| 2 | Chats CRUD + history schema (per-user) | backfill old `messages` into one "Imported" chat |
| 3 | Streaming endpoint + Chat page with sidebar, markdown, status chip | parity check vs Gradio streaming |
| 4 | Builds / Parts / Mods / Profile endpoints + panels | reuse `ui/tables.py` logic as JSON serializers |
| 5 | ShipViewer (R3F parametric) wired to build JSON | geometry contract §3.5 |
| 6 | Docker + CI + README updates; deploy to the Space | Turso required there |
| 7 | Delete Gradio (`app.py`, `ui/`, gradio dep, `/gradio` mount); final sweep | after parity is confirmed |

Definition of parity before phase 7: every Gradio feature (chat incl. streaming + model
pinning, build save/load/outcome, parts search, mods table, profile, quota display) has
a working SPA equivalent and one full streamed design turn is verified in the deployed
Space.

---

## 7. Risks & gotchas

- **Blocking agent in async server**: every agent/LLM call is sync — always pump through
  a worker thread (`anyio.to_thread`) or the event loop stalls other users. Keep
  `default_concurrency` per route modest; the OpenRouter chain retries inside the agent
  are long-running, so the SSE connection must not time out (uvicorn default
  keep-alive is fine; disable proxies' read timeouts on the stream route).
- **Shared mutable state**: `Agent` instances hold `last_budget`; with multiple users,
  move that state into the request scope (per-turn), not agent-level.
- **Session cookie over HTTP locally**: set `https_only=False` when not behind TLS —
  gate it on `settings` (e.g. `COOKIE_SECURE = os.getenv("ENV") == "prod"`).
- **CSRF**: SameSite=Lax + JSON-only APIs + no cross-site form posts covers the
  practical risk; add `Origin` checking on mutating routes for belt-and-braces.
- **Rate limiting sign-up**: trivial to abuse on a public Space — add a simple
  per-IP limiter (slowapi) on `/api/auth/*` in phase 6.
- **Existing data**: `migrate.py` must be idempotent and back up `data/user.db` first.
- **parts.db on two PCs** stays exactly as today (ingest → HF dataset → pull).
- **Do not run the old `app.py` and `backend/api.py` simultaneously** during migration —
  they share `data/user.db`; the API mounts Gradio instead (ASGI sub-app) so one process
  owns the SQLite connection.

## 8. What explicitly does NOT change

The CLI (`kerbal-copilot ingest|pull-data|search|ask|eval`), the parts-database
pipeline, the agent's tool contract and system prompt, the delta-v maths, the daily
budget model, and the knowledge notes — the SPA is strictly a new face over the same
engine.
