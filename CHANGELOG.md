# Changelog

## [1.0.0] — 2026-12-14
### Added
- URL-based SPA routing (`/studio*`, `/classrooms*`, `/timetable*`, `/reports*`, `/lectures/:id`) with `/` → `/studio` redirect and modular FastAPI `APIRouter` architecture (`classpulse/api/`, `classpulse/core/`).
- Studio video analysis across `Upload video` (including naturally ordered frame-folder import and lecture timestamp offset), `Live feed` (`rtsp://...` with credential redaction and auto-reconnect), and local `Webcam` using Hybrid G (`E02` + `YOLO11n` + `ByteTrack` on `mps`).
- Official 90/70 detector confidence colour bands kept separate from role verification across live preview, Studio overlay, and annotated MP4 exports.
- PostgreSQL persistence (`alembic` `0001`–`0005`) for recordings, sessions, observations, classrooms, normalized zone calibrations, dated/recurring timetables, lecture occurrences, idempotent `lecture_events`, and `exception_reports`.
- XLSX/CSV bulk imports with preview, row-level validation, explicit confirmation, and idempotent re-imports for Classrooms and Timetable.
- Automatic `ScheduledLectureMonitor`, `LecturePunctualityEngine` (`5m` grace, `15m` cutoff, subsequent arrival, doorway departure/return, `300s` final grace, `75%` presence criterion, `no_data`/uncertain separation), `LectureHistoryRepository`, in-app alerts, and PDF/CSV/JSON exports.

### Fixed & Improved (1.0.0 Playback, Navigation & Upload)
- Decoupled native `<video>` playback FPS from neural inference sampling FPS, removed artificial real-time sleeps in `Monitor.recording()` for lookahead buffering, and added 60 Hz bounded linear tracking interpolation (`interpolateDetections`) in `useOverlayCanvas.js`.
- Added Studio analysis FPS presets (`Adaptive` 10 FPS default, `5`, `10`, `15`, `30` FPS) backed by `InferenceProfile` and `StartRequest.fps_preset`, plus real `Inference / Preview FPS` telemetry.
- Fixed desktop `.mobile-menu-btn` visibility, switched mobile navigation `Drawer` to `side="left"` (keeping Notifications on `side="right"`), and removed the redundant `permitted_local_test` upload 403 gate while fixing `uploaded.recording?.id` extraction.
- Rebuilt the frontend from scratch in lightweight React 19 (JavaScript/JSX), Vite, React Router 7, standard CSS3 (Grid/Flexbox), offline-bundled Iconify Lucide icons, and local Inter/JetBrains Mono typography (`Direction A: Precision Monitoring`, documented in `DESIGN.md`), replacing the legacy `web/` static assets.
- Archived obsolete legacy modules (`activate.py`, `demo.py`, `scenarios.py`, `exam_diagnostics.py`, `verification.py`), intermediate training runs (`runs/`, `artifacts/training/`, `artifacts/recovery/`), unused checkpoints, notebooks, and redundant phase-specific documentation to `private-data/archive/v1_cleanup/`.
- Consolidated product versioning to `1.0.0` across FastAPI metadata, React Studio UI, and documentation.
