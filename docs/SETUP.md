# ClassPulse 1.0.0 — Setup & Installation

## 1. System Requirements
- **OS & Hardware:** macOS (Apple Silicon M2, 8 GB unified memory recommended for MPS) or Linux/macOS CPU.
- **Python:** 3.11
- **PostgreSQL:** 17+
- **Media:** FFmpeg (`ffmpeg` and `ffprobe` on `PATH`)
- **Optional RTSP Demo Server:** `mediamtx` + `ffmpeg`

## 2. Installation
```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-ml.txt
```
For development/testing tools (Playwright, pytest):
```sh
.venv/bin/python -m pip install -r requirements-dev.txt
```

## 3. PostgreSQL & Environment Configuration
1. Create the PostgreSQL role and databases (`classpulse` and `classpulse_test`):
   ```sh
   createuser -P classpulse_app
   createdb -O classpulse_app classpulse
   createdb -O classpulse_app classpulse_test
   ```
2. Copy `.env.example` to `.env` and set `CLASSPULSE_DB_PASSWORD`.
3. Apply migrations:
   ```sh
   .venv/bin/alembic upgrade head
   CLASSPULSE_DB_NAME=classpulse_test .venv/bin/alembic upgrade head
   ```

## 4. Model Files
Place the two active weights (not tracked for redistribution without license compliance) under `artifacts/models/`:
- `artifacts/models/yolo11n.pt` (Ultralytics COCO person detector)
- `artifacts/models/trained/teacher_yolo11n_E02.pt` (E02 teacher candidate detector)

## 5. Local Camera Credentials (Optional)
Never place RTSP passwords in Git or PostgreSQL. Assign a `camera_credential_ref` (e.g. `cam_cs101`) to a classroom and provide credentials locally via either:
- Environment variable: `CLASSPULSE_CAM_CRED_CAM_CS101="user:password"`
- Local ignored JSON: `private-data/runtime/camera_credentials.json`

## 6. Start the Application
```sh
.venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
```
Open <http://localhost:8000/studio>.
