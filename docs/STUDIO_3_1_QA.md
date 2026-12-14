# ClassPulse Studio 3.1 QA

This report records the actual local database, API, inference, and browser checks for the Studio 3.1 cleanup. QA must use `classpulse_test`; the application database must remain free of QA rows.

## Environment

- PostgreSQL 17 on loopback; application role `classpulse_app` is a non-superuser.
- Schema revision: Alembic `0001`.
- Selected model: `teacher_yolo11n_E02_recovered_v1`.
- Device: Apple Silicon MPS availability is checked during the run.
- Test input: locally generated blank H.264 fixture only; previously restricted and institutional recordings are not used for QA.

## Checks

- [x] `/` loads Studio; `/legacy` and retired dashboard assets return 404.
- [x] Studio has no Advanced console link, timetable selector, or legacy asset request.
- [x] PostgreSQL connects; application database starts with zero domain rows.
- [x] Test footage upload, required local-use confirmation, automatic decode validation, preview, standalone analysis, detections, and annotated H.264 export work on `classpulse_test`.
- [x] Recording/session/observation/output rows persisted in PostgreSQL and were visible through the sessions API after inference completed.
- [x] Hybrid G loaded the selected E02 checkpoint and completed eight frames with actual device `mps`.
- [x] Previously restricted checksums remain denied; local confirmation cannot unlock them.
- [x] Desktop and 375px mobile Studio layouts were inspected in Chrome.
- [x] JavaScript/Python syntax and Alembic drift checks pass; 49 targeted vision/role tests pass.
- [x] API route inventory has no legacy dashboard, timetable, report, exam, calibration, evaluation, or webcam-analysis endpoints.

The short generated blank fixture correctly produced zero people and zero detections. It exercised upload, decoding, inference, persistence and export; it does not establish classroom detection accuracy.

Regression scope: `tests/test_temporal_tracking.py`, `tests/test_spatial_intelligence.py`, `tests/test_role_intelligence.py`, and `tests/test_hybrid_intelligence.py` produced 49 passes (one obsolete calibration-route assertion deselected). The full suite cannot collect four modules (`test_continuity`, `test_guided_review`, `test_m6_robustness`, and `test_session_pipeline`) because they import the intentionally removed simulated `Monitor.fixture`/`Monitor.DEMO` APIs. With those four collection blockers excluded, the legacy suite reports 152 passed and 58 failed. Its failures assert removed Operations Console routes, SQLite ledger/latest.json behavior, exam/timetable workflows, or simulated monitor/CLI contracts; this broad legacy suite is not a passing Studio 3.1 suite.

## Screenshots

Chrome screenshots were captured during the QA run: desktop Studio initial state, 375px mobile layout, and completed browser inference with the local blank test video. The screenshots are present in the accompanying task transcript; no screenshot files were added to the repository.
