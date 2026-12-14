# ClassPulse 1.0.0 — Repository Audit & Release Readiness

**Audit Date:** 2026-12-14  
**Baseline Commit:** `b3d9b89` (`backup-pre-v1-cleanup` recovery branch created)  
**Target Version:** `1.0.0`

## 1. Repository Footprint (Before vs. After)

| Metric | Baseline (`b3d9b89`) | After Cleanup (`1.0.0`) | Notes |
|---|---:|---:|---|
| Tracked files (`git ls-files`) | 342 | 200 | Before staging `docs/REPOSITORY_AUDIT.md` (+1) |
| `artifacts/` size | 372M | 16M | Retained `yolo11n.pt` & `teacher_yolo11n_E02.pt` |
| `private-data/` size | 5.7G | 6.1G | Archived `runs/`, `notebooks/`, recovery/training, obsolete docs/scripts under `private-data/archive/v1_cleanup/` |
| `.git/` size | 276M | 276M | History preserved untouched (see Section 4) |
| Total workspace size | 7.7G | 7.7G | All original recordings, weights, and archived research preserved locally |

### Consolidated Directory Structure

- `classpulse/` — Modular monolith backend:
  - `classpulse/core/` (`config.py`: `APP_NAME = "ClassPulse"`, `APP_VERSION = "1.0.0"`, paths, model defaults, `ALLOWED_HOSTS`, storage limits)
  - `classpulse/api/` (`pages.py`, `classrooms.py`, `timetable.py`, `reports.py`)
  - `classpulse/server.py` — Thin FastAPI application entry point mounting the 4 `APIRouter`s (`63` OpenAPI paths)
  - Domain, CV, and persistence modules (`detectors.py`, `tracking.py`, `intelligence.py`, `fusion.py`, `posture.py`, `annotator.py`, `progressive.py`, `live_feed.py`, `webcam.py`, `calibration.py`, `classroom_timetable.py`, `occurrences.py`, `punctuality.py`, `policy.py`, `exception_reports.py`, `lecture_history.py`, `bulk_import.py`, `database.py`, `models.py`, `repositories.py`, etc.)
- `web/` — Studio frontend (`studio.html`, `studio.css`, `studio.js`, `tokens.css`) with `?v=100` cache-busters and `About ClassPulse 1.0.0`
- `alembic/` — PostgreSQL migrations up to `0005 (head)`
- `docs/` — Consolidated documentation (`API_REFERENCE.md`, `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `DEMO_GUIDE.md`, `MODEL_CARD.md`, `REQUIREMENTS.md`, `SETUP.md`, `VIVA_PREPARATION.md`, `REPOSITORY_AUDIT.md`)
- `tests/` — Focused unit and integration tests for Studio, Live Feed, Classrooms, Timetable, Punctuality, Presence/Departure, Exception Reports, Lecture History, Routing/Imports, and Policy

## 2. Archived & Removed Technical Debt

All removed tracked artifacts were untracked (`git rm --cached`) and archived locally under `private-data/archive/v1_cleanup/` rather than destroyed:

- **Training & Notebook Artifacts:** `runs/` (33 files), `notebooks/` (5 files), `artifacts/recovery/`, `artifacts/training/`
- **Unused Model Weights:** `scb5_yolov7.pt`, `yolo11s.pt`, `teacher_nano_baseline.pt` (retained only production weights `artifacts/models/yolo11n.pt` and `artifacts/models/trained/teacher_yolo11n_E02.pt`, SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`)
- **Obsolete Legacy Modules:** `classpulse/activate.py`, `classpulse/demo.py`, `classpulse/scenarios.py`, `classpulse/exam_diagnostics.py`, `classpulse/verification.py`
- **Obsolete Legacy Tests & Scripts:** `tests/test_package_b.py`, `tests/test_package_c.py`, `tests/test_package_d.py`, `tests/test_sprint.py`, `tests/test_conditional_verification.py`, `tests/test_milestones.py`, `tests/test_api.py`; `ml/fetch_assets.py`, `ml/m35_ablation.py`, `ml/m4_lecture_eval.py`, `ml/m6_benchmark.py`, `ml/replay_research.py`, `ml/tournament.py`, `ml/verify_package_a.py`, `ml/test_model_video.py`
- **Phase-Specific Docs:** 44 superseded phase/sprint reports moved from `docs/` to `private-data/archive/v1_cleanup/docs/`
- **Certificates:** Untracked `auto.crt` and `auto.key` moved to `private-data/runtime/`; `.gitignore` updated with `*.crt`, `*.key`, `*.pem`

## 3. Dependency & Database Audit

- **Spreadsheet Imports:** `classpulse/bulk_import.py` parses XLSX/CSV using the Python standard library (`zipfile` + `xml.etree.ElementTree` + `csv`), so `openpyxl` is not required.
- **Database & Migrations:** PostgreSQL with SQLAlchemy + Psycopg + Alembic (`0005 (head)` verified on both the primary database and `classpulse_test`). No database reset or migration squashing was performed.

## 4. Git History & Privacy / Publication Strategy

- **Secrets Check:** Git history contains **no** `.env`, `.crt`, `.key`, `.pem`, or `.sqlite3` files.
- **Large Historical Blobs:** Prior commits in `.git/` (total `276M`) still contain large `.pt` weight snapshots (including `scb5_yolov7.pt` 74.8 MB, `epoch*.pt` / `best.pt` ~26.5 MB each, `yolo11s.pt` 19.3 MB, and baseline `.pt` files ~5.5–5.6 MB).
- **Recommended Remediation Before Any Public GitHub Push:** Because history was intentionally preserved during this local release, run `git filter-repo` (e.g., stripping large historical `.pt` blobs >10 MB or moving weights to Git LFS / release assets) on a fresh clone before pushing to a public remote.

## 5. Verification Summary (`1.0.0`)

- **Python & JS Syntax:** `compileall -q classpulse` and `node --check web/studio.js` exited `0`.
- **Migrations:** `alembic current` -> `0005 (head)` on both primary and `classpulse_test` databases.
- **Focused Regression Suite (`classpulse_test`):** `37 passed, 1 warning, 4 subtests passed in 23.72s` across Studio contracts, progressive streaming, Live Feed (Phase 3.4), Classrooms/Timetable (Phase 3.5), Punctuality (Phase 3.6), Presence/Departure (Phase 3.7), Exception Reports (Phase 3.8), Lecture History (Phase 3.9), Final Gaps (Phase 4.1), Routing/Imports (Phase 4.4), and Policy.
- **Live Server & Chrome Verification (`http://localhost:8000`):**
  - `/api/health` returned HTTP `200` with `"version":"1.0.0"`, `"profile":"hybrid_g"`, `"database":"PostgreSQL"`, `"database_status":"connected"`.
  - Headless Chrome verified `/studio`, `/studio/live-feed`, `/classrooms`, `/timetable`, `/reports`, `/reports/history` with HTTP `200`, `0` page errors, `0` 4xx asset responses, and live RTSP connect (`rtsp://127.0.0.1:8554/classroom` -> `connected`).

## 6. Remaining Limitations

- **Independent Institutional Accuracy:** Independent human-labeled institutional classroom evaluation remains unmeasured; generated/staged validation fixtures and external clips must not be presented as institutional classroom accuracy.
- **Git History Size:** `.git/` remains `276M` locally until `git filter-repo` is run prior to public publication.
