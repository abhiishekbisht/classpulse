# ClassPulse

ClassPulse is a local-first classroom video analysis and scheduled camera monitoring application. It uses FastAPI, Jinja2, vanilla JavaScript, and PostgreSQL. The Hybrid G3 inference pipeline combines an E02 teacher detector, a YOLO11n person detector, and ByteTrack to estimate teacher-role presence.

## What it does

- **Studio** analyzes authorized recordings and camera streams with timestamped overlays, a presence timeline, and annotated MP4 export. Decode failures and interrupted jobs retain their status and saved observations.
- **Classrooms and Timetable** manage camera assignments, classroom calibration, and timezone-aware dated or recurring lectures.
- **Reports** opens Video Summaries first and includes class-start, early-end, and lecture-history views with human review and PDF, CSV, and JSON exports.
- **Administration** supports role-based access, TOTP MFA, audit logs, retention controls, and PostgreSQL backups.

Teacher-role estimates indicate supported observations. Timetable names are scheduling metadata. Reports distinguish uncertain time and missing footage from confirmed absence. Field accuracy and sustained capacity depend on the camera and deployment conditions. See the [model card](docs/MODEL_CARD.md) and [acceptance checklist](docs/RELEASE_ACCEPTANCE_CHECKLIST.md).

## Local setup

Install Python 3.11, PostgreSQL, and FFmpeg. Create a PostgreSQL role and database for ClassPulse using the settings in `.env.example`. Then run:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-ml.txt
cp .env.example .env
# Fill in your local PostgreSQL settings in .env.
.venv/bin/alembic upgrade head
CLASSPULSE_EVALUATION_MODE=0 .venv/bin/python -m classpulse.cli create-super-admin
CLASSPULSE_EVALUATION_MODE=0 CLASSPULSE_DEV_HTTP_COOKIES=1 \
  .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
```

Open [Studio](http://127.0.0.1:8000/studio) and sign in. For inference, provision authorized local checkpoints at the paths registered in [selected-model.json](configs/selected-model.json) and [person_detector.json](configs/person_detector.json). The registries record the expected SHA-256 checksums. Recorded analysis supports CPU and can use MPS or CUDA when available. See the [setup runbook](docs/SETUP.md) for deployment and camera configuration.

## Repository layout

| Path | Contents |
| --- | --- |
| `classpulse/` | Application, API, templates, browser code, and inference pipeline |
| `configs/` | Shared settings, detector registries, and examples |
| `migrations/` | Alembic migrations |
| `tests/` | Application, inference, and regression tests |
| `scripts/`, `ml/` | Operational checks, evaluation, and reproducible research tooling |
| `docs/` | Architecture, API, operations, and acceptance records |

For development, install `requirements-dev.txt`, create a separate PostgreSQL database ending in `_test`, and apply the migrations there. Run pytest with `CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test`. The full suite also uses registered local checkpoints and a loopback RTSP fixture. See the [setup runbook](docs/SETUP.md) for fixture instructions.

Keep recordings, reports, credentials, weights, and generated evaluation files in local ignored storage. The Git tree carries model registries and asset provenance. Ignore rules govern new files. Previously committed artifacts may still exist in Git history.

[Architecture](docs/ARCHITECTURE.md) · [API](docs/API_REFERENCE.md) · [Security](docs/SECURITY.md) · [Backup and recovery](docs/DISASTER_RECOVERY.md)
