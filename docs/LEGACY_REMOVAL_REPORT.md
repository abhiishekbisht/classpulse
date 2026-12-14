# ClassPulse Studio 3.1 Legacy Removal Report

## Removed from the active application

- Removed `/legacy` and the old dashboard/static routes for the Operations Console.
- Removed API routes for demos, history, reports/review/export, evidence review, timetable, calibration settings, model evaluation, exam diagnostics, guided demo, and webcam inference.
- Removed the Advanced console links and the legacy-only UI copy from Studio.
- Deleted `web/index.html`, `web/app.js`, `web/styles.css`, and `web/guide.html`. The static route only serves Studio assets.
- Deleted `classpulse/guide.py`, which depended on the removed scripted monitor and report-review workflow.
- Removed timetable-occurrence requirements from the analysis API and `Monitor.start`; one validated recording now starts an independent analysis session.
- Removed SQLite persistence from active recording, session, and observation access. SQLite is not imported by the Studio server or its active repositories; PostgreSQL is required and Alembic owns schema changes.
- Removed the server's recording rescan, generated demo video, reports, and webcam/exam workflow routes.

## Retained

The E02 checkpoint, YOLO11n checkpoint, selected model registry, inference profiles, video decoder/validator, safe local storage helpers, checksum/fingerprint verification, Hybrid G detector/tracking/spatial-temporal pipeline, source timestamps, frame boxes, and H.264 annotator remain. Existing project recordings, external test videos, research data, model artifacts, permission evidence, and Git history were not removed.

Research and reproducibility modules remain where model and experiment scripts still depend on them. They are not imported by `classpulse.server` and do not register routes in the production Studio. The history of the old interface remains in Git and historical build records; it is not served by the application.

## Preserved restrictions

Before resetting the database, the old recording catalog was inspected read-only. It contained three unique uploaded checksums in the `institutional_pending` state and no matching permission grant files. Those three checksums are kept in the ignored `private-data/recording-authorizations/previously-restricted.sha256` denylist. This file only blocks access; it does not authorize any recording. The original video files remain in place.

## Routes after cleanup

Active routes are `/`, the three Studio static assets, `/api/health`, recording list/detail/upload/validation/media, analysis start/status/stop, session listing, sampled detections, and annotated MP4 export/playback. `/legacy`, `/api/timetable`, `/api/reports`, `/api/history`, `/api/evaluation`, `/api/calibration`, `/api/exam-diagnostics`, `/api/guide`, and webcam inference routes return 404.

## SQLite reset inventory

After stopping the app and confirming no open database handles or port 8000 server, only these five project runtime files were removed:

- `private-data/runtime/recordings.sqlite3`
- `private-data/runtime/reports.sqlite3`
- `private-data/runtime/detections.sqlite3`
- `private-data/runtime/reports.sqlite3-wal`
- `private-data/runtime/reports.sqlite3-shm`

No `occurrences.sqlite3` or other ClassPulse SQLite file existed in the runtime inventory. Historical application records were not copied to PostgreSQL. After QA cleanup, both `classpulse` and `classpulse_test` contain zero rows in `recordings`, `analysis_sessions`, `observations`, and `analysis_outputs`; the production database remains at Alembic revision `0001`. Model, recording, testing, research, and permission-evidence files were left intact.
