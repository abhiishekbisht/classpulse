# ClassPulse 1.0.0

ClassPulse is a local-first classroom video analysis, scheduled RTSP monitoring, and lecture punctuality system built for Apple Silicon (`mps`) and PostgreSQL.

## Core Capabilities
- **Studio (`/studio`):** Analyze permitted uploaded videos (`/studio/upload`, including extracted frame-folder import and lecture timestamp offset alignment), live RTSP streams (`/studio/live-feed` with credential redaction and auto-reconnect), and local browser webcams (`/studio/webcam`) using Hybrid G (`E02` + `YOLO11n` + `ByteTrack` + spatial/temporal role intelligence).
- **Classrooms (`/classrooms`):** Classroom CRUD, local `camera_credential_ref` binding, interactive normalized `[0..1]` polygon calibration (`Teaching Zone` & `Entrance Zone`), and XLSX/CSV bulk import with preview and confirmation.
- **Timetable (`/timetable`):** Dated and recurring schedules with same-classroom overlap prevention, timezone-aware `LectureOccurrence`s, automatic scheduled RTSP monitoring, and row/weekly-grid XLSX/CSV bulk import.
- **Reports & History (`/reports`, `/reports/history`):** Real-time punctuality (`5m` grace, `15m` cutoff, subsequent arrival, `300s` final grace, `75%` presence criterion), automatic idempotent exception reports (`late_start`, `unattended_lecture`, `early_departure`, `below_75_presence`), human review, in-app alerts, and PDF/CSV/JSON exports.

## Quick Start
1. Install Python 3.11, PostgreSQL 17, and FFmpeg (`brew install postgresql@17 ffmpeg`).
2. Install dependencies:
   ```sh
   python3.11 -m venv .venv
   .venv/bin/python -m pip install -r requirements-ml.txt
   ```
3. Configure `.env` from `.env.example` and apply migrations:
   ```sh
   cp .env.example .env
   .venv/bin/alembic upgrade head
   ```
4. Start the single-worker server:
   ```sh
   .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
   ```
5. Open <http://localhost:8000/studio>.

## Documentation
- [Architecture & Developer Guide](docs/ARCHITECTURE.md)
- [Setup & Installation](docs/SETUP.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [API Reference](docs/API_REFERENCE.md)
- [Evaluator Demo Guide](docs/DEMO_GUIDE.md)
- [Model Card & Evaluation Status](docs/MODEL_CARD.md)
- [Requirements Traceability](docs/REQUIREMENTS.md)
- [Viva Preparation](docs/VIVA_PREPARATION.md)
- [Security Architecture](docs/SECURITY.md)
- [Repository Audit](docs/AUDIT_20261215.md)

## Presence & Punctuality Configuration
Tunables are centralized in [`configs/classpulse.yaml`](configs/classpulse.yaml) and loaded by `classpulse/core/config.py`:
- **`teacher_present_conf: 0.50`** — Chosen above the raw detector candidate floor (`0.449`) to suppress borderline student/background false positives while preserving recall for seated or partially occluded teachers across `>= 0.90` (green `#1f9d55`), `0.70–<0.90` (yellow `#f2b01e`), and `< 0.70` (red `#d62839`) confidence bands.
- **Temporal confirmation:** `arrival_confirm_sec: 10`, `departure_confirm_sec: 120`, `role_release_sec: 5`, `no_data_after_sec: 60`.
- **Punctuality rules:** `on_time_grace_min: 5`, `not_attended_after_min: 15`, `early_end_cutoff_min: 5`, `presence_criterion: 0.75`.
