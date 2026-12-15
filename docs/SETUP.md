# ClassPulse 1.0.0 — Setup & Runbook

## 1. Prerequisites
- **Hardware:** Apple Silicon Mac (tested on MacBook M2, 8 GB unified memory, macOS).
- **Python:** Python 3.11+ with `.venv` created in the repository root.
- **Node.js:** Node 22+ (tested on v24.19.0) & npm (only needed when rebuilding `frontend/`).
- **PostgreSQL:** Running local PostgreSQL 15+ instance.
- **FFmpeg:** Required for video validation, RTSP stream capture, and H.264 annotated MP4 export.

## 2. Environment Configuration
1. Copy `.env.example` to `.env` (never commit `.env`):
   ```bash
   cp .env.example .env
   ```
2. Ensure databases exist and run Alembic migrations:
   ```bash
   .venv/bin/alembic upgrade head
   CLASSPULSE_DB_NAME=classpulse_test .venv/bin/alembic upgrade head
   ```

## 3. Production Startup (FastAPI serving compiled React SPA)
```bash
# Optional: rebuild React frontend if frontend/src was modified
cd frontend && npm install && npm run build && cd ..

# Provision initial Super Admin (hidden password prompt)
.venv/bin/python -m classpulse.cli create-super-admin

# Start ClassPulse 1.0.0 on port 8000 (use CLASSPULSE_DEV_HTTP_COOKIES=1 for local HTTP only)
CLASSPULSE_DEV_HTTP_COOKIES=1 .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` (unauthenticated requests redirect to `/login`). See [SECURITY.md](SECURITY.md) for MFA recovery and production hardening (`CLASSPULSE_ENV=production`).

## 4. Frontend Development Mode
Run FastAPI on port `8000` and Vite dev server on `5173` (proxies `/api/*` to `127.0.0.1:8000`):
```bash
cd frontend && npm run dev
```

## 5. Verification Commands
```bash
# Syntax & migration check
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m compileall -q classpulse
.venv/bin/alembic current

# Frontend production build check
cd frontend && npm run build && cd ..

# Focused backend & routing tests
CLASSPULSE_DB_NAME=classpulse_test PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  tests/test_studio32_contract.py tests/test_routing_and_imports_phase44.py -v
```
