# Sprint Status — Studio 3.2

Implemented progressive same-source video inference, live/fast processing, report drawer, PDF/CSV/JSON outputs, automatic fast-mode MP4, session recovery and actual M2 benchmarks. PostgreSQL revision0001 retained without reset. Production server is running on loopback8000.

Browser verified live results on QA and fast results on production. Focused41 tests pass, broader53 vision checks pass. Independent proficiency cannot be measured from available auditable labels. Remaining unverified browser steps and long-session report limit are documented in STUDIO_3_2_QA.md; acceptance is not fully verified.

No webcam/CCTV AI, timetable, attendance, punctuality, training or downloads added.

## Phase 3.3 status — 14 December 2026

Live webcam capture, neural processing, PostgreSQL observations and PDF/CSV/JSON report generation are implemented. Two real Chrome FaceTime camera sessions ran and stopped; synchronized bounding boxes, track IDs, camera release and uploaded-video preview were verified. One virtual-background false candidate was visible, so teacher-role accuracy remains unverified. The guide's scheduled CCTV, punctuality and Class Start/Early End reports remain outside Phase 3.3.

## Phase 3.4 status — 14 December 2026

Live RTSP stream ingestion (`classpulse/live_feed.py`), `/api/live-feed/*` endpoints, visible `#stream-url` input, credential redaction, automatic reconnection with `no_data` interruption recording, PostgreSQL observation persistence, and PDF/CSV/JSON report generation are implemented and active on `http://127.0.0.1:8000/`. Verified via focused tests (`tests/test_live_feed_phase34.py`, `tests/test_progressive32.py`, `tests/test_studio32_contract.py`) and a live Chrome session against `rtsp://127.0.0.1:8554/classroom` (`T0001 0.90 candidate` live preview, `21` persisted observations, PDF/CSV/JSON report links, and clean disconnect).

## Phase 3.5 status — 14 December 2026

Classroom CRUD, normalized teaching/entrance zone calibration (`calibration.py`), Timetable CRUD (dated & recurring with overlap prevention), timezone-aware lecture occurrences, and Studio lecture/offset association are implemented and persisted in PostgreSQL via Alembic `0002`. Verified via focused tests (`8 passed` in `3.55s`) and Chrome E2E on `http://127.0.0.1:8000/` (`CS-34C3` → calibration → `Linear Algebra` → associated live RTSP run → reload persistence). Punctuality calculations remain unimplemented per Phase 3.5 scope.

## Phase 3.6 status — 14 December 2026

Automatic scheduled classroom monitoring (`ScheduledLectureMonitor`), lecture lifecycle & punctuality state machine (`LecturePunctualityEngine` with 5-minute grace, 15-minute unattended cutoff, subsequent-arrival preservation, and `no_data`/`uncertain_role` separation), idempotent PostgreSQL `lecture_events` (`alembic` `0003`), and Studio's compact Lecture Status panel are implemented. Verified via `17` focused rule-boundary and policy tests (`1.15s`) and Chrome E2E on `http://127.0.0.1:8000/`. Departure/early-end reporting and presence-ratio evaluation remain outside Phase 3.6.

## Phase 3.7 status — 14 December 2026

Doorway-supported teacher departure/return tracking (`departure:N`, `return:N` via `event_key`), `early_end` (`>300s` before scheduled end), cumulative presence/absence/uncertain/`no_data` intervals, 75% presence ratio bounds, automatic end-of-lecture finalization, and local `camera_credential_ref` resolution for scheduled feeds are implemented and persisted in PostgreSQL (`alembic` `0004`). Verified via `18` focused tests (`0.67s`) and Chrome on `http://127.0.0.1:8000/`.

## Phase 3.8 status — 14 December 2026

Automatic exception report generation (`late_start`, `unattended_lecture`, `early_departure`, `below_75_presence`) persisted in PostgreSQL (`alembic` `0005` with `uq_exception_reports_occ_key`), live outcome updates on subsequent return/arrival, unobserved upper-bound fix (`0.0%–100.0% PENDING / UNCERTAIN` for zero-observation lectures), and Studio's `Reports` tab (filtering, human review, PDF/CSV/JSON export) are implemented. Verified via `8` focused tests (`1.07s`) and Chrome on `http://127.0.0.1:8000/`.

## Phase 3.9 status — 14 December 2026

Lecture History (`completed`, `active`, `upcoming`, `missed`, `uncertain`) with `Normal lecture` / `Provisional violation` / `Insufficient evidence` distinction, date/classroom/faculty/status filters, consolidated daily PDF/CSV exports, and in-app notifications for pending exceptions and camera failures are implemented. Verified via `6` focused tests (`1.40s`) and Chrome on `http://127.0.0.1:8000/`.

## Phase 4.0 Final Evaluator Acceptance — 14 December 2026

Engineering and controlled demo workflow **PASS** (`33 passed, 4 subtests passed in 4.05s`, `0` browser page errors, real-neural `mps` controlled validation `0.0s` arrival error and `0.0166` presence-ratio error, Alembic `0005`). Independent institutional field evaluation remains **PENDING** due to unavailable human-annotated unseen college classroom labels. See [FINAL_EVALUATOR_ACCEPTANCE.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/FINAL_EVALUATOR_ACCEPTANCE.md).

## Phase 4.1 Final Gap Closure — 14 December 2026

90/70 confidence colour bands (`progressive.py`, `studio.js`, `annotator.py`), naturally ordered extracted frame-folder import (`frame_folder.py`), confirmed-departure uncertainty reclassification, full real-neural `mps` lifecycle (`late_start`, `departure:1`, `return:1`, `departure:2`, `early_end`, `below_75_presence`), exact production policy boundaries (`300s`/`900s`), and live scheduled RTSP monitoring (`rtsp://127.0.0.1:8554/classroom`) are verified (`6` tests passed in `6.35s`, Chrome E2E passed). Independent institutional evaluation remains pending human-annotated unseen classroom ground truth.

## Phase 4.4 Routing & Bulk Imports — 14 December 2026

URL-based SPA routing (`/` → `/studio`, `/studio/*`, `/classrooms*`, `/timetable*`, `/reports*`, `/lectures/:id`) and XLSX/CSV Classroom & Timetable bulk imports (preview, row-level errors, explicit confirmation, idempotent re-imports, and `ScheduledLectureMonitor` integration) are verified (`5` tests passed in `13.17s`, Chrome E2E passed with `0` page errors).
