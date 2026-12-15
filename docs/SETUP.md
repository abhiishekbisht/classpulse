# ClassPulse 1.0.0 — Setup & Runbook

## 1. Prerequisites
- **Hardware:** Apple Silicon Mac (tested on MacBook M2, 8 GB unified memory, macOS).
- **Python:** Python 3.11+ with `.venv` created in the repository root.
- **PostgreSQL:** Running local PostgreSQL 15+ instance.
- **FFmpeg:** Required for video validation, RTSP stream capture, and H.264 annotated MP4 export.
- **Optional (for live RTSP testing):** MediaMTX (`mediamtx`) listening on `127.0.0.1:8554`.

## 2. Installation & Environment Configuration
1. Create a virtual environment and install all runtime and AI inference dependencies (`requirements-ml.txt` includes `requirements.txt`):
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements-ml.txt
   # Optional for running automated tests & Playwright E2E:
   .venv/bin/pip install -r requirements-dev.txt
   ```
2. Copy `.env.example` to `.env` (never commit `.env`):
   ```bash
   cp .env.example .env
   ```
3. Ensure databases exist and run Alembic migrations:
   ```bash
   .venv/bin/alembic upgrade head
   CLASSPULSE_DB_NAME=classpulse_test .venv/bin/alembic upgrade head
   ```

## 3. Production Startup (FastAPI serving Jinja2 + Vanilla JS + WebSockets)
```bash
# Provision initial Super Admin (hidden password prompt)
.venv/bin/python -m classpulse.cli create-super-admin

# Start ClassPulse 1.0.0 on port 8000 (use CLASSPULSE_DEV_HTTP_COOKIES=1 for local HTTP only)
CLASSPULSE_DEV_HTTP_COOKIES=1 .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` (unauthenticated requests redirect to `/login`). See [SECURITY.md](SECURITY.md) for MFA recovery and production hardening (`CLASSPULSE_ENV=production`).

## 4. Verification Commands
```bash
# Dependency & syntax check
.venv/bin/pip check
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m compileall -q classpulse
.venv/bin/alembic current

# Full test suite (start RTSP fixture in another terminal first: bash scripts/rtsp_fixture.sh)
CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_DEV_HTTP_COOKIES=1 .venv/bin/python -m pytest -q
```
