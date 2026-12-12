# Deploying the FastAPI backend on Northflank (free Sandbox)

This is the reference backend deployment for the live site. Northflank's **Sandbox**
plan is free and **always on** (no sleeping): 2 services, 1 database, up to
$20/mo of resources — the backend fits on `nf-compute-20` (0.2 vCPU / 512 MB,
≈ $5/mo, inside the Sandbox allowance).

The frontend stays on **Netlify** (kerbal-copilot.netlify.app); Netlify's
`/api/*` proxy is pointed at whichever backend URL is live, so the browser
keeps a single origin (cookies + SSE work).

## Steps (~15 min, once)

1. Sign up at northflank.com → choose the **Sandbox** plan. The signup may ask
   for a card that is *verified only* (never charged on Sandbox — confirm in
   their pricing FAQ before entering it).
2. **Create service → Build from Git repository** → connect GitHub → pick
   `BlazingPh0enix/mission-control` → build type **Dockerfile** (the repo's
   `Dockerfile` builds the SPA and runs uvicorn on port 7860).
3. Port: **7860, protocol HTTP**, public → Northflank assigns
   `https://<svc>-<hash>.code.run` (HTTPS included).
4. **Environment variables** (service → Environment):
   - `SECRET_KEY` — same value as local `.env` (session cookies + key crypto)
   - `COOKIE_SECURE` — `1`
   - `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` — same values (Turso free tier)
   - `HF_TOKEN` / `HF_DATA_REPO` — read token + dataset id (parts.db download)
   - `OPENROUTER_API_KEY` — server fallback key (admin account only)
   - `PUBLIC_ORIGIN` — `https://kerbal-copilot.netlify.app`
   - `DATA_DIR` — `/tmp/data`
5. First deploy takes a few minutes (npm build + uv install). Check the
   service's **Logs** tab until `Application startup complete` shows.
6. Verify: `https://<svc>.code.run/api/health` → `{"status": "ok"}`.
7. Flip the Netlify proxy to this URL: edit `netlify.toml` (root) and
   `frontend/public/netlify.toml` — replace the `/api/*` target
   `https://themaskedone-kerbal-copilot.hf.space/api/:splat` with
   `https://<svc>.code.run/api/:splat` — then redeploy the SPA on Netlify.

## Notes

- The service needs no persistence: everything user-facing lives in Turso.
  `parts.db` is downloaded from the private HF dataset at startup.
- Northflank's ingress passes SSE through; the chat stream is a POST-based
  `text/event-stream` response.
- To stop paying attention entirely: Sandbox services are always on, so no
  cron/pinger is needed (unlike Render/SnapDeploy free tiers).
