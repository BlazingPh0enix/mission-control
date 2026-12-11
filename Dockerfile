# Kerbal Copilot Space (Docker SDK): FastAPI backend + built React SPA.
# The app must listen on port 7860 (Spaces requirement).

# --- stage 1: build the SPA -------------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- stage 2: python runtime ------------------------------------------------
FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml README.md uv.lock ./
COPY src/ src/
COPY backend/ backend/
COPY knowledge/ knowledge/
# the SPA comes from the node build stage (frontend/dist is gitignored)
COPY --from=frontend /build/dist frontend/dist/
RUN uv sync --frozen --no-dev --extra turso

# data lives on a Turso cloud replica (free tier) so restarts keep accounts
ENV DATA_DIR=/tmp/data
EXPOSE 7860
CMD [".venv/bin/uvicorn", "backend.api:app", "--host", "0.0.0.0", "--port", "7860"]
