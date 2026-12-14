# Changelog

## [1.0.0] — 2026-12-14
### Added
- URL-based SPA routing (`/studio*`, `/classrooms*`, `/timetable*`, `/reports*`, `/lectures/:id`) with `/` → `/studio` redirect and modular FastAPI `APIRouter` architecture (`classpulse/api/`, `classpulse/core/`).
- Studio video analysis across `Upload video` (including naturally ordered frame-folder import and lecture timestamp offset), `Live feed` (`rtsp://...` with credential redaction and auto-reconnect), and local `Webcam` using Hybrid G (`E02` + `YOLO11n` + `ByteTrack` on `mps`).
- Official 90/70 detector confidence colour bands kept separate from role verification across live preview, Studio overlay, and annotated MP4 exports.
- PostgreSQL persistence (`alembic` `0001`–`0005`) for recordings, sessions, observations, classrooms, normalized zone calibrations, dated/recurring timetables, lecture occurrences, idempotent `lecture_events`, and `exception_reports`.
- XLSX/CSV bulk imports with preview, row-level validation, explicit confirmation, and idempotent re-imports for Classrooms and Timetable.
- Automatic `ScheduledLectureMonitor`, `LecturePunctualityEngine` (`5m` grace, `15m` cutoff, subsequent arrival, doorway departure/return, `300s` final grace, `75%` presence criterion, `no_data`/uncertain separation), `LectureHistoryRepository`, in-app alerts, and PDF/CSV/JSON exports.

### Changed
- Rebuilt the frontend from scratch in lightweight React 19 (JavaScript/JSX), Vite, React Router 7, standard CSS3 (Grid/Flexbox), offline-bundled Iconify Lucide icons, and local Inter/JetBrains Mono typography (`Direction A: Precision Monitoring`, documented in `DESIGN.md`), replacing the legacy `web/` static assets.
- Archived obsolete legacy modules (`activate.py`, `demo.py`, `scenarios.py`, `exam_diagnostics.py`, `verification.py`), intermediate training runs (`runs/`, `artifacts/training/`, `artifacts/recovery/`), unused checkpoints, notebooks, and redundant phase-specific documentation to `private-data/archive/v1_cleanup/`.
- Consolidated product versioning to `1.0.0` across FastAPI metadata, React Studio UI, and documentation.
