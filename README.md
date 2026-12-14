# ClassPulse Studio 4.0

ClassPulse Studio is a local-first classroom video analysis, scheduled RTSP monitoring, and lecture punctuality application. The workflow supports:

- **Studio:** `Upload video` (with optional lecture association & timestamp offset), `Live feed` (`rtsp://...` with credential protection & auto-reconnect), and `Webcam` (local in-memory Hybrid G detection).
- **Classrooms:** Classroom CRUD, local `camera_credential_ref` binding, and visual normalized polygon calibration (`Teaching Zone` & `Entrance Zone`).
- **Timetable:** Dated & recurring schedules with same-classroom overlap prevention and timezone-aware lecture occurrences.
- **Reports & Lecture History:** Automatic exception reports (`late_start`, `unattended_lecture`, `early_departure`, `below_75_presence`), human review, `Lecture History`, in-app alerts, and PDF/CSV/JSON exports.

Institutional recordings that were previously restricted remain blocked. Assigned faculty is timetable metadata only, not model-verified identity.

## Run locally

1. Install PostgreSQL 17, Python 3.11, and FFmpeg/OpenCV support. On Apple Silicon, install the project dependencies with:

   ```sh
   .venv/bin/python -m pip install -r requirements-ml.txt
   ```

2. Copy `.env.example` to `.env` and set the local ClassPulse PostgreSQL password. Create the `classpulse` database and `classpulse_app` role as described in [PostgreSQL setup](docs/POSTGRESQL_SETUP.md).

3. Apply the schema and start one loopback-only server worker:

   ```sh
   .venv/bin/alembic upgrade head
   .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
   ```

4. Open <http://127.0.0.1:8000>. `/api/health` reports model and PostgreSQL readiness. The server does not create SQLite fallbacks or create the schema automatically. If PostgreSQL is unavailable, the error identifies the local service and connection settings to check.

PostgreSQL persists recording metadata, validation metadata, analysis sessions, sampled observations, and output metadata. Video files remain on disk under ignored `private-data/`; PostgreSQL does not store video bytes. Run migrations before starting after a schema change.

## Privacy and local test footage

On upload, confirm that the selected video is permitted local test footage. The application validates the file extension and size, stores it beneath the project’s private recording directory, computes SHA-256, and checks that OpenCV/FFmpeg can decode a frame and read source timing. Playback and analysis use the validated file and recheck its fingerprint.

Local test confirmation does not grant permission to previously restricted institutional footage. Known restricted checksums are retained in the ignored `private-data/recording-authorizations/previously-restricted.sha256` denylist; it preserves denial only and contains no permission grants. Do not edit it to add permission evidence.

## Inference

Studio selects Hybrid G automatically from the existing configuration. It uses the selected E02 teacher detector, the current 640px/5 FPS operating profile, tracking, and the existing spatial/temporal role intelligence. It does not retrain or download weights. The selected checkpoint and pretrained model files remain under `artifacts/models/`.

Analysis is standalone and does not require timetable or lecture-occurrence records. Frame timestamps stay separate from timezone-aware database timestamps. Sampled observations are flushed in bounded batches. The annotated MP4 is stored on disk and its path, size, and checksum are persisted in PostgreSQL.

## Database setup and verification

See [database schema](docs/DATABASE_SCHEMA.md), [PostgreSQL setup](docs/POSTGRESQL_SETUP.md), and [architecture](docs/ARCHITECTURE.md). Tests must use a separate database whose name ends in `_test`; application records are protected from test setup.

## Project documentation

- [Final demo guide](docs/FINAL_DEMO_GUIDE.md)
- [Technical overview](docs/TECHNICAL_OVERVIEW.md)
- [Viva preparation](docs/VIVA_PREPARATION.md)
- [Final evaluator acceptance](docs/FINAL_EVALUATOR_ACCEPTANCE.md)
- [Requirements checklist](docs/REQUIREMENTS.md)
- [Build log](docs/BUILD_LOG.md)
- [Sprint status](docs/SPRINT_STATUS.md)

The repository retains historical model research, experiment evidence, source recordings, training datasets, and Git history.
