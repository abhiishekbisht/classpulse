# ClassPulse 1.0.0 — Architecture & Developer Guide

## 1. Directory Structure
```text
classpulse/
├── core/
│   └── config.py             # Centralized settings, APP_VERSION ("1.0.0"), model & storage defaults
├── api/
│   ├── pages.py              # "/" -> "/studio" redirect, SPA HTML routes, static assets
│   ├── classrooms.py         # Classroom CRUD, calibration, XLSX/CSV import endpoints
│   ├── timetable.py          # Schedule/occurrence CRUD, punctuality status/finalize, bulk import
│   └── reports.py            # Exception reports, review, history, consolidated exports, alerts
├── server.py                 # Thin FastAPI entry point, lifespan lock, health, upload/live/webcam/monitor
├── models.py                 # SQLAlchemy 2.x PostgreSQL models
├── database.py               # Engine & session configuration
├── repositories.py           # Recording & AnalysisSession persistence
├── classroom_timetable.py    # Classroom & Timetable repositories + overlap validation
├── bulk_import.py            # Zero-dependency XLSX/CSV parser/writer & transactional import
├── punctuality.py            # LecturePunctualityEngine & ScheduledLectureMonitor
├── exception_reports.py      # Idempotent ExceptionReport persistence & PDF/CSV/JSON export
├── lecture_history.py        # LectureHistoryRepository, daily consolidated exports, notifications
├── monitor.py / live_feed.py / webcam.py / progressive.py
├── detectors.py / tracking.py / intelligence.py / calibration.py / annotator.py
└── policy.py / recordings.py / recording_authorization.py / frame_folder.py
web/
├── studio.html / studio.css / tokens.css / studio.js
migrations/versions/          # Alembic 0001 through 0005
```

## 2. Data Flow
1. **Ingestion:** `Upload video` (`POST /api/recordings/upload` or `import-folder`), `Live feed` (`rtsp://...`), or `Webcam` (`getUserMedia` JPEG frames). Only one heavy inference worker runs at a time (`409 Conflict` mutual exclusion).
2. **Vision Pipeline:** `E02` (`640px`, `mps`) + `YOLO11n` (`640px`, `mps`) → `deduplicate_detections` → `UltralyticsByteTrackAdapter` + `TrackManager` → `TeacherIntelligence` (`hybrid_g`). Boxes render with 90/70 confidence bands while keeping role verification separate.
3. **Punctuality & Reporting:** Linked `LectureOccurrence`s feed `LecturePunctualityEngine` (`Policy`: `300s` grace, `900s` cutoff, `300s` end grace, `75%` minimum ratio) → idempotent `lecture_events` & `exception_reports` in PostgreSQL.

## 3. Developer Guide
- **Add an API route:** Add or extend an `APIRouter` under `classpulse/api/` and include it in `classpulse/server.py`. Keep business logic in `classpulse/` service/repository modules, not in route handlers.
- **Modify the database:** Update `classpulse/models.py`, create a new Alembic revision in `migrations/versions/` (`alembic revision -m "..."`), and apply with `.venv/bin/alembic upgrade head`. Never reset PostgreSQL or squash applied migrations.
- **Update frontend UI:** Edit `web/studio.html`, `web/studio.css`, and `web/studio.js` without introducing external JS build frameworks; verify syntax with `node --check web/studio.js`.
- **Modify the vision pipeline:** Model paths and operating thresholds live in `configs/inference_profiles.json`, `configs/tracking_profiles.json`, `configs/role_intelligence_profiles.json`, and `classpulse/core/config.py`.
