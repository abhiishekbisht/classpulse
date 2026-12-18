# Changelog

## [1.2.0] — 2026-12-18 (Evaluation Readiness & Functional Fixes)
### Added
- **Evaluation Mode (`CLASSPULSE_EVALUATION_MODE=1`):** Loopback-restricted evaluation mode (refuses `production`, overrides `demo_mode`) with idempotent Argon2id-hashed `admin`/`admin123` and `superadmin`/`superadmin123` accounts, simplified `/login` with credential fill buttons, simplified `/admin/users` (MFA columns hidden), and single-command launcher [scripts/run_evaluation.py](file:///Users/datalynx/Downloads/classpulse_starter/scripts/run_evaluation.py) using isolated `classpulse_eval` DB.
- **Documentation & Tests:** Added [EVALUATION_GUIDE.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/EVALUATION_GUIDE.md), [FINAL_FUNCTIONAL_AUDIT.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/FINAL_FUNCTIONAL_AUDIT.md), and [test_evaluation_readiness.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_evaluation_readiness.py) (`152 passed, 10 subtests passed, 0 failed`).

### Fixed & Removed
- **Calibration Persistence (`Uncalibrated` after Save):** Added authoritative `_calibration_status()` (`calibrated`, `partially_calibrated`, `uncalibrated`) in `classpulse/classroom_timetable.py` and wired it in `classpulse/static/js/classrooms.js`.
- **Dated Lecture Scheduling (`schedule_id: Field required`):** Fixed `classpulse/static/js/timetable.js` to submit Dated Lectures to `POST /api/timetable/schedules` (`schedule_kind: "dated"`), fixed `listSchedules` `[object Object]` query bug, and added double-submit lock + clean validation messages.
- **Fresh Upload Validation & Admin Row Actions:** Auto-validated newly uploaded recordings in `studio.js` before playback/monitoring, and fixed UUID string IDs (`Number()` → string) in `admin_users.js`.
- **Webcam Removal:** Removed Webcam tab, controls, and browser `getUserMedia` handlers from `studio.html`/`studio.js`; `/studio/webcam` redirects `307` to `/studio/upload` while preserving shared `WebcamInferenceManager` for RTSP.

## [1.1.1] — 2026-12-15 (QA Stabilization)
### Fixed
- **Corrupted Import Crash (`BUG-01`):** Handled `zipfile.BadZipFile`, `ET.ParseError`, `KeyError`, and `UnicodeDecodeError` in `classpulse/bulk_import.py` to return HTTP `422` instead of `500`.
- **Exception Review Notes (`BUG-02`):** Fixed `review_notes` → `review_note` payload key in `classpulse/static/js/reports.js` so reviewer notes persist.
- **WebSocket Monitor Handshake (`BUG-03`):** Installed missing `websockets` into `.venv` and added brief channel-registration wait in `classpulse/server.py` (`/ws/monitor/{identifier}`).
- **Session Complete Report Fetch (`BUG-04`):** Gated `api.getAnalysisReport()` in `classpulse/static/js/studio.js` on `st?.lifecycle === "COMPLETED"`, eliminating `409 Conflict` errors on live-feed stop.
- **Consolidated Export Filters & Favicon (`BUG-05`, `BUG-06`):** Synced active filters onto consolidated PDF/CSV links in `reports.js` and added inline SVG favicon in `base.html`.
- **Added Regression Suite:** `tests/test_qa_stabilization.py` (`148 passed, 10 subtests passed, 0 failed`).

## [1.1.0] — 2026-12-15
### Added & Improved (Teacher Intelligence V2, Calibration & Reports)
- **Hybrid G2 (`adaptive_v2`) Teacher-Role Intelligence:** Persistent primary teacher track retention (`retention_confidence_floor = 0.22`), controlled role-continuity decay (`role_continuity_hold_seconds = 3.0`), `board_area` / `teacher_desk` / `ignore_regions` / `behavior_hint` / `lecture_context_hint` evidence fusion, and `operator_assisted` confirmation (`classpulse/intelligence.py`, `classpulse/session.py`, `configs/role_intelligence_profiles.json`).
- **Selective High-Res Crop Fallback:** Added `selective_crop_predict()` (`classpulse/detectors.py`) and opt-in `Fusion` crop fallback (`classpulse/fusion.py`) with accurate original-frame coordinate mapping and NMS deduplication.
- **Teacher-First Annotation Hierarchy:** Added `Teacher Focus` mode (`teacher_only` default, `teacher_and_others`, `diagnostic`) in Studio, thick primary box with 90/70/red confidence bands, dashed uncertain candidate outline, muted grey secondary person boxes, and HiDPI DPR canvas scaling (`classpulse/static/js/overlay.js`, `classpulse/static/js/studio.js`, `classpulse/annotator.py`).
- **Full-Screen 6-Zone Calibration Workspace:** Upgraded `classrooms.html` & `classrooms.js` with near-full-screen/full-screen canvas, zoom & pan, frame seeking, vertex dragging, undo/redo, reset, preview toggle, and normalized `[0..1]` storage for `teaching_zone`, `teacher_desk`, `board_area`, `seating_zone`, `entry_exit_doorway`, and `ignore_regions`.
- **Premium Session Report, Interactive Timeline & PDF Export:** Added proportional clickable presence timeline (with hover details and click-to-seek), visual evidence gallery with full-screen lightbox (`studio.html`, `studio.js`), and redesigned ReportLab PDF export (`classpulse/analysis_report.py`).
- **Verification:** `144 passed, 10 subtests passed, 0 failed` (with live MediaMTX/FFmpeg RTSP); unseen 58-frame evaluation (`MIT18_06SC_110526_B2_300k`) improved Recall from `61.90%` to `85.71%` and F1 from `76.47%` to `91.14%`.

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
