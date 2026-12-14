# ClassPulse 4.0 — Final Evaluator Acceptance

## 1. Requirements Audit
| Evaluator Requirement | Status | Implementation, UI, API & Verification Evidence |
|---|---|---|
| Teacher-specific classroom detection (not every person as teacher) | **Implemented (Provisional Role)** | Hybrid G (`E02` teacher + `yolo11n` person + `UltralyticsByteTrackAdapter` + spatial/temporal `TeacherIntelligence`) across Upload, Live Feed, and Webcam (`mps`). Assigned faculty remains timetable metadata only. |
| Per-frame confidence & role bands | **Implemented** | `PreviewChannel` (`progressive.py`), `drawDetections` (`studio.js`), and `ClassroomVideoAnnotator` (`annotator.py`) apply exact `>=90%` green, `70–89%` amber, `<70%` red/coral bands with separate role tags. |
| Video upload & frame-folder import | **Implemented** | MP4/MOV/AVI/MKV upload + `import_frame_folder()` (`classpulse/frame_folder.py`, `/api/recordings/import-folder`) with natural ordering (`frame_2` before `frame_10`), explicit FPS, validation, Hybrid G, and reports. |
| Live RTSP feed & real-time status | **Implemented** | `LiveFeedManager` (`classpulse/live_feed.py`), `/api/live-feed/*`, `PreviewChannel` SSE, credential redaction, auto-reconnect, and `ScheduledLectureMonitor` (`classpulse/punctuality.py`). Verified against `rtsp://127.0.0.1:8554/classroom` in Chrome. |
| Classroom & visual zone calibration | **Implemented** | `ClassroomRepository` (`classpulse/classroom_timetable.py`), `CameraCalibration.from_dict()` (`classpulse/calibration.py`), interactive `#cal-canvas` polygon editor in `Classrooms` tab, `/api/classrooms*`, Alembic `0002` & `0004`. |
| Timetable CRUD, overlap prevention & dated occurrences | **Implemented** | `TimetableRepository`, `409` same-classroom overlap prevention, `dated` & `recurring` schedules, timezone-aware `LectureOccurrence`s in `Timetable` tab, `/api/timetable/*`. |
| 5m grace, 15m cutoff, subsequent arrival & early-end | **Implemented** | `LecturePunctualityEngine` (`Policy`: `grace=300s`, `attendance_deadline=900s`, `end_grace=300s`), idempotent `lecture_events` (`uq_lecture_events_occ_key`), `early_departure`/`return` tracking. Verified in `test_punctuality_phase36.py` & `test_presence_departure_phase37.py`. |
| 75% presence criterion & `no_data`/uncertain separation | **Implemented** | Cumulative `present_seconds`, `absent_seconds`, `uncertain_seconds`, `no_data_seconds`, `[presence_ratio, presence_ratio_upper]`, `YES`/`NO`/`PENDING / UNCERTAIN`. Unobserved intervals contribute to `upper`; `no_data` never triggers violations. |
| Automatic exception reports, human review & PDF/CSV/JSON | **Implemented** | `ExceptionReportRepository` (`classpulse/exception_reports.py`, Alembic `0005`), live upsert & update on return, `/api/exception-reports*`, `Reports` tab with filtering, review, and PDF/CSV/JSON downloads. |
| Lecture History, consolidated daily PDF/CSV & alerts | **Implemented** | `LectureHistoryRepository` (`classpulse/lecture_history.py`), `/api/lecture-history*`, `/api/notifications`, `Lecture History` sub-tab, `Normal lecture` / `Provisional violation` / `Insufficient evidence` badges. |

## 2. Controlled Real-Neural Validation (`phase40_neural_validation.json`)
Executed using actual `E02` + `yolo11n` + `UltralyticsByteTrackAdapter` + `TeacherIntelligence` (Hybrid G on `mps`) over 60 frames derived from eligible `mit_a1.mp4` (`CC BY-NC-SA 4.0`) + empty classroom background frames under an accelerated 60s schedule (`grace=6s`, `deadline=15s`, `end_grace=10s`, `minimum_ratio=0.75`):
- **Inference Device:** `mps` (teacher) / `mps` (person), `60` frames analyzed, `64.12 ms` mean inference latency, `4.18 s` total wall time.
- **Report Finalization Latency:** `10.79 ms`.
- **Arrival Timestamp Error:** Ground truth `8.0s` vs observed `8.0s` (`0.0s` error).
- **Presence Ratio Error:** Ground truth `0.4333` vs observed `0.4167` (`0.0166` error due to confirmation/occlusion boundary intervals).
- **Outcomes & Deduplicated Events:** `lecture_status="ended_early"`, `early_end_status="ended_early"`, events `["lecture_started", "first_observation", "uncertain_role", "late_start", "role_confirmed", "departure:1", "early_end", "lecture_ended"]`, exceptions `["early_departure", "late_start"]`.

## 3. Model Evaluation & Honest Limitations
- **Historical Open-Corpus Aggregates (`docs/MODEL_PROFICIENCY.md`):** Preserved `experiment_g_comparison.json` reports development G precision `1.0`, recall `0.8879`, F1 `0.9406`, and former held-out split `0.9830` / `0.8047` / `0.8849`. These are **not** fresh independent institutional ground-truth measurements.
- **Remaining Limitations:**
  1. **Independent Institutional Labels Pending:** Fresh, human-annotated, unseen college classroom recordings are unavailable; real-world classroom precision, recall, F1, mAP@50, and tracking IDF1/HOTA remain **Not independently evaluated**.
  2. **Acceptance Posture:** Engineering, 90/70 confidence bands, frame-folder import, scheduled RTSP monitoring, and controlled real-neural lifecycle **PASS** (`phase41_neural_lifecycle.json`: `below_75_presence`, `early_departure:1`, `early_departure:2`, `late_start`); independent institutional field accuracy remains **PENDING** authorized ground-truth evaluation.

## 4. Reproducible Demo Instructions
1. Ensure PostgreSQL is running and migrations are current:
   ```sh
   .venv/bin/alembic upgrade head
   ```
2. Start the local server (single worker):
   ```sh
   .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
   ```
3. Open <http://127.0.0.1:8000>:
   - **Classrooms:** Create a classroom (with optional `rtsp://127.0.0.1:8554/classroom` and `camera_credential_ref`) and draw normalized `Teaching Zone` + `Entrance Zone` polygons.
   - **Timetable:** Schedule a dated or recurring lecture and click `Use in Studio`.
   - **Studio:** Analyze via `Upload video` (with optional `recording_offset_seconds`), `Live feed` (`rtsp://127.0.0.1:8554/classroom`), or `Webcam`, and monitor the `Lecture status` card.
   - **Reports:** Filter and review auto-generated `Exception Reports` (PDF/CSV/JSON) and inspect `Lecture History` + `Download Daily PDF / CSV`.

## 5. Phase 4.2 Independent Accuracy Validation Status
- **Blocker:** Independent human-labeled ground truth (`reviewed: true`, pixel `teacher_boxes`, `verified_absent`, and ground-truth arrival/departure timestamps) is unavailable in `private-data/external-testing/annotations/`.
- **Prepared Unseen Annotation Workflow:** Added [prepare_unseen_annotation_template.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/prepare_unseen_annotation_template.py) and generated `private-data/external-testing/annotations/unseen_pending_review/MIT18_06SC_110526_B2_300k_annotation_template.json` (61 frames @ 1 FPS, `reviewed: false`) for human annotation, paired with [accuracy.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/accuracy.py).
- **Rule Consistency Verified:** Temporary departures and subsequent returns (`early_departure:1` updated with `return_at`, `early_departure:2`, `below_75_presence`) are verified consistent with evaluator rules in `phase41_neural_lifecycle.json` and `tests/test_presence_departure_phase37.py`.
