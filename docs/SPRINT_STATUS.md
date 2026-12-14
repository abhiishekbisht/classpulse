# Sprint Status — ClassPulse Studio 3.1

**State:** ClassPulse Studio 3.1 implementation and local verification complete.

## Completed

- Audited the current working tree and preserved `.gitignore` as found.
- Confirmed actual HEAD was `9e1b23e`, not the supplied historical commit.
- Removed active legacy routes and dashboard files; `/` remains Studio and `/legacy` is absent.
- Added SQLAlchemy 2.x models, PostgreSQL repositories, Psycopg 3, Alembic configuration, and initial migration.
- Installed PostgreSQL 17 locally, created dedicated `classpulse_app` role and `classpulse` database, and bound the service to localhost.
- Created a separate `classpulse_test` database for QA.
- Refactored analysis start so a recording no longer needs a timetable occurrence.
- Added the local permitted-test confirmation and a denylist preserving known previously restricted footage.
- Added and completed docs for architecture, schema, PostgreSQL setup, legacy removal, and QA.
- Verified the actual application on port 8000 with an empty PostgreSQL catalog; browser console had no errors.
- Verified a separate `classpulse_test` upload, decode validation, preview, MPS Hybrid G analysis, persisted observations, and annotated H.264 export, then removed the exact QA upload/export and emptied the test database.
- Ran 49 targeted temporal, spatial, role, and annotation tests; syntax checks and Alembic drift check pass.

## Remaining test-suite limits

- The full suite cannot collect four modules that import removed simulated `Monitor.fixture` / `Monitor.DEMO` APIs (`test_continuity`, `test_guided_review`, `test_m6_robustness`, `test_session_pipeline`).
- When those modules are excluded, the legacy suite reports 152 passed / 58 failed because remaining tests assert removed Operations Console, SQLite/latest.json, exam/timetable, and report behavior. One removed-calibration-route assertion is excluded from the focused regression run.
- Screenshot captures were made during the Chrome QA run and shown in the task transcript; screenshots were not added as repository files.

## Deferred by scope

RTSP inference, webcam inference, timetables, punctuality, reporting, analytics, retraining, and new model research.
