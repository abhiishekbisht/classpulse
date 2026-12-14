# ClassPulse 1.0.0 — Evaluator Demonstration Guide

## 1. Startup
```sh
.venv/bin/alembic upgrade head
.venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
```
Optional RTSP classroom stream (`rtsp://127.0.0.1:8554/classroom`):
```sh
mediamtx &
ffmpeg -re -stream_loop -1 -i private-data/external-testing/normalized/development/mit_a1.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/classroom
```
Open <http://localhost:8000/studio>.

## 2. Walkthrough
1. **Classrooms (`/classrooms`):** Create a room (or bulk-import via `.xlsx`/`.csv` template), bind `rtsp://127.0.0.1:8554/classroom` + optional `camera_credential_ref`, draw normalized `Teaching Zone` and `Entrance Zone` polygons, and save.
2. **Timetable (`/timetable`):** Create a dated/recurring lecture (or import a timetable sheet), demonstrate `409 Conflict` overlap protection, and click **Use in Studio**.
3. **Studio (`/studio/live-feed`, `/studio/upload`, `/studio/webcam`):** Connect the RTSP stream (or upload a video / import a frame folder), start Hybrid G analysis, and observe real-time 90/70 confidence boxes, track IDs, and the live **Lecture status** card.
4. **Reports & Lecture History (`/reports`, `/reports/history`):** Filter and review auto-generated `Exception Reports` (`late_start`, `unattended_lecture`, `early_departure`, `below_75_presence`), download individual PDF/CSV/JSON reports, and inspect **Lecture History** + **Daily Consolidated PDF/CSV**.

## 3. Verified Rule & Lifecycle Tests
- `tests/test_final_gaps_phase41.py`: 90/70 confidence bands, natural frame-folder import, exact `300s`/`900s` production boundaries, live scheduled RTSP monitoring.
- `tests/test_presence_departure_phase37.py`: Multiple departures/returns, early end (`>300s` before end), `75.0%` criterion, `no_data` upper bound, credential resolution.
- `tests/test_exception_reports_phase38.py` & `tests/test_lecture_history_phase39.py`: Zero-observation upper-bound `PENDING / UNCERTAIN`, live exception upsert/return update, consolidated PDF/CSV, and notifications.
- `tests/test_routing_and_imports_phase44.py`: SPA routing, `/` → `/studio`, XLSX/CSV bulk imports, idempotency, and scheduler integration.
