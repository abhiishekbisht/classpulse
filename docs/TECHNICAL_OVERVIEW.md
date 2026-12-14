# ClassPulse 4.3 — Technical Overview

## 1. System Architecture
- **Frontend:** Lightweight vanilla HTML/CSS/JavaScript (`web/studio.html`, `web/studio.css`, `web/studio.js`, `web/tokens.css`) with 4 top-level views (`Studio`, `Classrooms`, `Timetable`, `Reports`).
- **Backend API:** FastAPI (`classpulse/server.py`) enforcing loopback `TrustedHostMiddleware`, single-worker `fcntl.flock` lock (`private-data/runtime/studio.lock`), and mutual exclusion (`409 Conflict`) across uploaded-video, live-RTSP, and webcam workers.
- **Database:** PostgreSQL 17 with SQLAlchemy 2.x (`classpulse/models.py`) and Alembic migrations `0001`–`0005` (`migrations/versions/`): `recordings`, `analysis_sessions`, `observations`, `analysis_outputs`, `classrooms`, `timetable_schedules`, `lecture_occurrences`, `lecture_events`, and `exception_reports`.

## 2. Hybrid G Detection, Tracking & Role Intelligence
- **Teacher Candidate Detector:** Custom-trained `E02` (`artifacts/models/trained/teacher_yolo11n_E02.pt`) at `640px`, candidate threshold `0.10`, role eligibility `0.35`, NMS IoU `0.70`.
- **Person Detector:** Pretrained `yolo11n.pt` (`artifacts/models/yolo11n.pt`) at `640px`, threshold `0.25`.
- **Tracking:** `UltralyticsByteTrackAdapter` + `TrackManager` (`classpulse/tracking.py`) with `deduplicate_detections` and anonymous session-local track IDs (`T0001`, …).
- **Spatial & Temporal Role Intelligence:** `TeacherIntelligence` (`classpulse/intelligence.py`, `configs/role_intelligence_profiles.json` `hybrid_g`) + `CameraCalibration` (`classpulse/calibration.py`).
- **Confidence Bands vs. Role:** Bounding boxes use official 90/70 confidence bands (`>=90%` green, `70–89%` amber, `<70%` coral/red, blue for other people) while keeping role state (`Reviewed Role` vs `Candidate`) explicitly separate.

## 3. Punctuality, Presence & Exception Reporting Engine
- **Policy Constants (`classpulse/policy.py`):** `grace = 300s` (5 min), `attendance_deadline = 900s` (15 min), `end_grace = 300s` (5 min before end), `minimum_ratio = 0.75` (75%).
- **State Machine (`classpulse/punctuality.py`):** Separates `first_observed_at` from `role_confirmed_at`, preserves `unattended_cutoff` on `subsequent_arrival_at`, tracks doorway-supported `departure:N` / `return:N` events without treating brief occlusions or `no_data` as absence, and computes `[presence_ratio, presence_ratio_upper]` where unobserved intervals contribute to `upper`.
- **Auto-Reports & History (`classpulse/exception_reports.py`, `classpulse/lecture_history.py`):** Upserts idempotent `ExceptionReport`s (`uq_exception_reports_occ_key`), updates them on subsequent return, and serves consolidated PDF/CSV history + `/api/notifications`.

## 4. Measured Apple Silicon (M2, 8 GB) Performance
- **Live / Webcam Hybrid G (`640px`, `5 FPS`, `mps/mps`):** `32.90–64.12 ms` mean inference latency, `553.6–613.4 MB` peak RSS (`webcam_mps_benchmark.json`, `phase40_neural_validation.json`).
- **Controlled Neural Lecture Lifecycle (`60` frames, `mps/mps`):** `0.0s` arrival error (`phase40_neural_validation.json`), `0.0166` presence-ratio error, `10.79 ms` report finalization; full arrival/departure/return/early-end/below-75% lifecycle verified in `phase41_neural_lifecycle.json`.

## 5. Provenance, Dependencies & Limitations
- **Dependencies:** Python 3.11, PostgreSQL 17, FFmpeg, OpenCV, PyTorch (MPS), Ultralytics, FastAPI, SQLAlchemy 2, Alembic, ReportLab (`requirements-ml.txt`).
- **Dataset Provenance:** Open-license `MIT OCW 18.06SC` (`CC BY-NC-SA 4.0`) and `OUC-CGE` (`OSF Open-Access Non-Commercial Research`); restricted institutional footage remains blocked via SHA-256 denylist.
- **Honest Limitations:** Independent human-annotated unseen institutional classroom ground truth is not yet available (`docs/MODEL_PROFICIENCY.md`); independent precision, recall, F1, mAP@50, and tracking accuracy remain unmeasured until human annotations are completed via `ml/prepare_unseen_annotation_template.py`.
