# ClassPulse AI — Competition Evaluation Guide

## 1. Prerequisites
- macOS (Apple Silicon M2 8 GB+ recommended for MPS) or Linux/macOS with Python 3.11+
- PostgreSQL 16+ running locally (`127.0.0.1:5432`)
- FFmpeg (`ffmpeg` on `PATH`)
- Pretrained & fine-tuned weights present in `artifacts/models/yolo11n.pt` and `artifacts/models/trained/teacher_yolo11n_E02.pt`
- Virtual environment `.venv` installed (`pip install -r requirements-ml.txt`)

## 2. Single-Command Evaluation Startup
```bash
.venv/bin/python scripts/run_evaluation.py
```
This launcher:
1. Verifies Python dependencies and required model weights.
2. Creates/migrates an isolated PostgreSQL evaluation database (`classpulse_eval`) without touching development/production records.
3. Idempotently seeds the two evaluation accounts with Argon2id password hashes.
4. Starts FastAPI on `http://127.0.0.1:8000` with `CLASSPULSE_EVALUATION_MODE=1` (loopback-only, refuses `CLASSPULSE_ENV=production`).

## 3. Evaluation Credentials
Open **http://127.0.0.1:8000/login** (or click the **Fill** buttons on the login page):
- **Administrator (`admin` role):** `admin` / `admin123` (Studio, Classrooms, Calibration, Timetable, Reports)
- **Super Administrator (`super_admin` role):** `superadmin` / `superadmin123` (All operational views + `/admin/users` account & security audit management)

## 4. Core Evaluation Workflows
1. **Add & Calibrate a Classroom (`/classrooms`):**
   - Click **+ Add Classroom**, enter room code, department, camera label (RTSP URL is optional for recorded-video analysis).
   - Click **Calibrate** to open the full-screen 6-zone workspace (`Teaching area`, `Teacher desk`, `Board area`, `Student seating`, `Entrance & exit`, `Ignore region`), draw vertices, and click **Save Calibration**. Status updates to **Calibrated** (or **Partially Calibrated** if `Teaching area` is omitted) and persists across reloads.
2. **Schedule a Lecture (`/timetable`):**
   - Click **+ Schedule Lecture**, choose **Dated Lecture** (or **Recurring Weekly**), select classroom, subject, faculty metadata, date/weekday, and start/end time (`Asia/Kolkata`).
3. **Analyze Uploaded Footage (`/studio/upload`):**
   - Drag/drop or choose an MP4/MOV/AVI/MKV file (automatically validated before playback), optionally link a scheduled lecture occurrence, select FPS preset (`Adaptive 10 FPS`, `5`, `10`, `15`, or `30`), and click **Start analysis**.
   - Use **Teacher Focus** (`Teacher only`, `Teacher + others`, `Diagnostic candidates`), click the proportional **Presence Timeline** to seek, open **View analysis report**, or **Export annotated MP4 / PDF / CSV / JSON**.
4. **Optional Live RTSP Demonstration (`/studio/live-feed`):**
   - In a second terminal, run `./scripts/rtsp_fixture.sh` to publish `rtsp://127.0.0.1:8554/classroom`, then click **Connect** → **Start detection** in Studio.

## 5. Resetting Only the Isolated Evaluation Database
```bash
dropdb --if-exists classpulse_eval && .venv/bin/python scripts/run_evaluation.py
```

## 6. Known Limitations
- Webcam input was intentionally removed for the competition scope (`/studio/webcam` redirects to `/studio/upload`).
- `MIT18_06SC_110526_B2_300k_annotation_template.json` has `58/60` human-reviewed frames (`2` unreviewed frames excluded).
- Model faculty/teacher role detection does not perform biometric or personal identity verification; faculty names are timetable metadata.
