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

## Production camera and monitoring configuration

- Set `CLASSPULSE_ENV=production` and `CLASSPULSE_CAMERA_NETWORKS` to the approved camera CIDRs. Use numeric RTSP, RTSPS, or RTMP camera addresses in that scope. Keep camera credentials in the existing credential reference store. Apply an egress allowlist at the network boundary as well, including for redirects handled by the decoder.
- Serve production over HTTPS through a local reverse proxy. Preserve WebSocket upgrades and streaming for Studio. Secure cookies stay enabled in production. Run one Uvicorn worker because the application owns a single camera/inference slot and a local scheduler lease.
- Set the institutional timezone on timetable entries. Recurring schedules materialize when they become due in that timezone. Link the camera to the appropriate classroom and verify the assignment before the scheduled period.
- Start and upgrade with the existing virtual environment and PostgreSQL backup procedure. Verify `/api/health`, an authenticated system dialog, and a local loopback camera session after startup. The scheduled worker resumes a still-active session from its durable snapshot and marks the interruption as No Data. Back up private report artifacts together with the database before a production upgrade. See [SECURITY.md](SECURITY.md).

- A super-admin can change bounded punctuality settings under **Timetable → Monitoring policy** after recent authentication. Changes are stored with the administrator and timestamp in the private runtime policy file and apply to new captures. Back up that file with local runtime configuration.
- To record a substitution or cancel a future lecture without deleting it, use `PUT /api/timetable/occurrences/{occurrence_id}/assignment` with a reason and either `substitute` or `cancelled: true`. The change is audited. A recurring occurrence can be materialized first when an individual date needs cancellation.
- Preview retention under **Data & Storage Management** before authorizing cleanup. Verified published reports and evidence remain available. Exported observation CSVs remain the archive for pruned samples, even if Studio's live observation index no longer includes the old rows.

- Set `CLASSPULSE_CLOSED_DATES` to the institution's published local closure dates in `YYYY-MM-DD` format, separated by commas. Scheduled monitoring skips those dates. To revise a recurring slot, create the same classroom, weekday, time window, and timezone with **Effective from** set to the new revision date. Earlier occurrences remain attached to their original revision. A materialized occurrence can be changed separately through the audited assignment endpoint.
- `CLASSPULSE_AUTO_RETENTION=preview` runs an audited retention forecast during an idle scheduler tick, at most once per UTC day. `apply` enables actual cleanup under the same safeguards. An empty setting disables automatic maintenance. Set `CLASSPULSE_RETENTION_OBSERVATION_DAYS` and `CLASSPULSE_RETENTION_TEMP_DAYS` to the approved periods before enabling it. Published reports, evidence, and benchmark artifacts are preserved.

## Isolated institutional deployment

Follow [INSTITUTIONAL_PILOT_GUIDE.md](INSTITUTIONAL_PILOT_GUIDE.md) for HTTPS proxy termination, camera-network onboarding, capacity gates, and approved staff access. Set production settings in the environment or the private project `.env` before process startup. The reverse proxy must forward the original Host matching `CLASSPULSE_PUBLIC_ORIGIN`. See [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md) for backup and restore verification.
