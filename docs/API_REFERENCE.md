# ClassPulse 1.0.0 — API & Route Reference

## Frontend SPA Routes (`classpulse/api/pages.py`)
- `GET /` → `307` redirect to `/studio`
- `GET /studio`, `/studio/upload`, `/studio/live-feed`, `/studio/webcam`
- `GET /classrooms`, `/classrooms/{id}`
- `GET /timetable`, `/timetable/{classroomId}`
- `GET /reports`, `/reports/{id}`, `/reports/history`
- `GET /lectures/{id}`

## Health & Recordings
- `GET /api/health` — Database, model readiness, and `version` (`"1.0.0"`).
- `GET /api/recordings`, `GET /api/recordings/{id}`
- `POST /api/recordings/upload` — Multipart video upload with SHA-256 & storage guard.
- `POST /api/recordings/import-folder` — Import naturally ordered image folder (`folder_path`, `fps`).
- `POST /api/recordings/{id}/validate` — FFmpeg/OpenCV decode validation.
- `GET,HEAD /api/recordings/{id}/media` — Byte-range media streaming.

## Inference & Monitoring (Single Active Worker)
- `POST /api/monitor` — Start uploaded-video Hybrid G analysis (optional `lecture_occurrence_id`, `recording_offset_seconds`).
- `GET /api/monitor/{id}`, `GET /api/monitor/{id}/stream` (SSE), `POST /api/monitor/{id}/stop`, `POST /api/monitor/stop`
- `GET /api/monitor/{id}/detections`, `POST /api/monitor/{id}/export-annotated-mp4`, `GET /api/monitor/{id}/annotated-mp4`
- `GET /api/monitor/{id}/report`, `GET /api/monitor/{id}/report.{json,csv,pdf}`, `GET /api/monitor/{id}/evidence/{filename}`
- `GET /api/sessions`
- `POST /api/live-feed/connect`, `POST /api/live-feed/start`, `POST /api/live-feed/{id}/stop`, `POST /api/live-feed/disconnect`, `GET /api/live-feed/status`
- `POST /api/webcam/start`, `POST /api/webcam/{id}/frame`, `POST /api/webcam/{id}/stop`

## Classrooms, Timetable & Punctuality
- `GET,POST /api/classrooms`, `PUT,DELETE /api/classrooms/{id}`, `PUT /api/classrooms/{id}/calibration`
- `GET /api/classrooms/import/template.{csv,xlsx}`, `POST /api/classrooms/import/preview`, `POST /api/classrooms/import/confirm`
- `GET,POST /api/timetable/schedules`, `DELETE /api/timetable/schedules/{id}`
- `GET,POST /api/timetable/occurrences`, `DELETE /api/timetable/occurrences/{id}`
- `GET /api/timetable/occurrences/{id}/status`, `POST /api/timetable/occurrences/{id}/finalize`
- `GET /api/timetable/import/template.{csv,xlsx}`, `POST /api/timetable/import/preview`, `POST /api/timetable/import/confirm`

## Exception Reports, History & Alerts
- `GET /api/exception-reports`, `GET /api/exception-reports/{id}`, `POST /api/exception-reports/{id}/review`, `GET /api/exception-reports/{id}/download.{json,csv,pdf}`
- `GET /api/lecture-history`, `GET /api/lecture-history/consolidated.{pdf,csv}`
- `GET /api/notifications`
