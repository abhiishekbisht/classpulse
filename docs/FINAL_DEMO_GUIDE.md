# ClassPulse 4.3 — Final Evaluator Demonstration Guide

## 1. Quick Startup Commands
1. **Start PostgreSQL (macOS Homebrew) & verify schema:**
   ```sh
   brew services start postgresql@17
   .venv/bin/alembic upgrade head
   ```
2. **Start RTSP Classroom Stream (if not already running on `rtsp://127.0.0.1:8554/classroom`):**
   ```sh
   mediamtx &
   ffmpeg -re -stream_loop -1 -i private-data/external-testing/normalized/development/mit_a1.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/classroom
   ```
3. **Start ClassPulse Studio (single worker, Apple Silicon MPS):**
   ```sh
   .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
   ```
   Open **<http://localhost:8000/>** (or <http://127.0.0.1:8000/>).

## 2. Final Evaluator Demonstration Sequence
1. **System Health & Studio Overview:** Point out minimal 4-tab navigation (`Studio`, `Classrooms`, `Timetable`, `Reports`), dark Studio workspace, 3 sources (`Upload video`, `Live feed`, `Webcam`), and 90/70 confidence band legend (`>=90%` green, `70–89%` amber, `<70%` coral, blue for other people).
2. **Classrooms & Visual Zone Calibration (`Classrooms` tab):**
   - Create a classroom (`Room ID`, `Department`, `Camera label`, `rtsp://127.0.0.1:8554/classroom`, optional local `camera_credential_ref`).
   - Draw normalized `[0..1]` `Teaching Zone` and `Entrance Zone` polygons on `#cal-canvas` (validated by `CameraCalibration.from_dict()`) and click **Save calibration**.
3. **Timetable & Overlap Prevention (`Timetable` tab):**
   - Create a dated or recurring lecture schedule (`Subject`, `Assigned faculty` noted as timetable metadata only, `Start/End`, `Timezone`).
   - Optionally demonstrate `409 Conflict` when attempting an overlapping lecture in the same classroom.
   - Click **Use in Studio**.
4. **Live RTSP Detection (`Studio` → `Live feed`):**
   - Verify `#stream-url` (`rtsp://127.0.0.1:8554/classroom`), click **Connect stream**, then **Start analysis**.
   - Show live moving bounding boxes, track IDs, people count, `Lecture status` card (`scheduled` → `awaiting_arrival` / `on_time` / `late_start`, presence, 75% criterion, event timeline), and **Stop** → **View analysis report** (PDF/CSV/JSON).
5. **Reports, Human Review & Lecture History (`Reports` tab):**
   - Inspect **Exception Reports** (`late_start`, `unattended_lecture`, `early_departure`, `below_75_presence`), filter by violation/review status, submit **Confirm violation** / **Dismiss**, and download PDF/CSV/JSON.
   - Switch to **Lecture History**, filter by date/classroom/faculty/status, inspect a final lecture summary (`Normal lecture` vs `Provisional violation` vs `Insufficient evidence`), and download **Daily PDF / Daily CSV**.

## 3. Reproducible Scenario Matrix (Automated & Accelerated Verification)
| Scenario | Rule / Criterion | Verified Command / Test |
|---|---|---|
| On-time arrival | `delay <= 300s` (5m grace) | `tests/test_final_gaps_phase41.py::test_exact_production_policy_boundaries` |
| Late start | `300s < delay <= 900s` (5–15m) | `tests/test_punctuality_phase36.py::test_late_start_within_15_minutes` |
| Unattended cutoff + subsequent arrival | `> 900s` without arrival, preserves cutoff on later return | `tests/test_punctuality_phase36.py::test_unattended_cutoff_and_subsequent_arrival_preserved` |
| Multiple departures & returns | `departure:1`, `return:1`, `departure:2`, `return:2` | `tests/test_presence_departure_phase37.py::test_multiple_departures_returns_early_end_and_deduplication` |
| Early end | Final departure `> 300s` before scheduled end | `tests/test_presence_departure_phase37.py::test_multiple_departures_returns_early_end_and_deduplication` |
| Below-75% presence & 75% boundary | `present / duration < 0.75` (`upper < 0.75`) | `tests/test_presence_departure_phase37.py::test_75_percent_boundary_and_unknown_coverage` |
| Camera failure (`no_data`) | Excluded from absence/violations; `upper` preserved | `tests/test_exception_reports_phase38.py::test_zero_observations_and_no_data_produce_no_violations` |
| Real-neural controlled lifecycle (`mps`) | `E02` + `yolo11n` + `ByteTrack` + `Hybrid G` | `private-data/external-testing/reports/phase41_neural_lifecycle.json` |

## 4. Representative Demonstration Artifacts
- **Annotated Classroom Videos (Git-ignored):**
  - `private-data/external-testing/outputs/selected_configuration/selectedE_mit_a1.mp4`
  - `private-data/external-testing/outputs/selected_configuration/selectedE_mit_edu.mp4`
  - `private-data/external-testing/outputs/selected_configuration/selectedE_ouc_high_v1.mp4`
  - `private-data/external-testing/outputs/selected_configuration/comparison_ouc_high_v1.mp4`
- **Generated Session PDFs:** Under `private-data/outputs/<session_id>/report.pdf` (plus live `/api/exception-reports/{id}/download.pdf` and `/api/lecture-history/consolidated.pdf`).
