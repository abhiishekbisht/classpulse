# ClassPulse Studio 3.0 — UI Implementation Roadmap

## Phase 1 (Completed)
- Created standalone design tokens ([web/tokens.css](file:///Users/datalynx/Downloads/classpulse_starter/web/tokens.css)) and Studio workspace ([web/studio.html](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.html), [web/studio.css](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.css), [web/studio.js](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.js)) served at `/`.
- Preserved the full 10-view Operations Console ([web/index.html](file:///Users/datalynx/Downloads/classpulse_starter/web/index.html)) at `/legacy` during migration.
- Connected `Upload video` end-to-end to `/api/recordings/upload`, `/api/recordings/{id}/validate`, `/api/timetable`, `/api/monitor` (`hybrid_g`), `/api/monitor/{id}/detections`, and `/api/monitor/{id}/export-annotated-mp4`.
- Left `Live feed` and `Webcam` AI inference explicitly disabled/marked pending in Phase 1 (browser webcam preview only).

## Phase 2B (Completed — Real-Time Webcam AI Detection)
- Added [classpulse/webcam.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/webcam.py) (`WebcamInferenceManager`) and `/api/webcam/{start,stop,status,frame}` in [classpulse/server.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/server.py) with single-worker lock (`409` conflict guard), 1-slot bounded buffer, no disk recording, and Hybrid G MPS inference (`640px`, `5 FPS`, never claiming `role_confirmed=True` from bare webcam).
- Integrated camera device selection (`#webcam-device`), mirror toggle (`#mirror-cam-btn`), `5 FPS` frame capture, and synchronized mirrored/fullscreen overlay rendering into [web/studio.html](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.html) and [web/studio.js](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.js).
- Verified via [docs/WEBCAM_QA_REPORT.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/WEBCAM_QA_REPORT.md) and [docs/UI_PHASE_2B_WEBCAM.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/UI_PHASE_2B_WEBCAM.md).

## Phase 2A / Future (Pending Approval)
- Live RTSP stream ingestion & frame sampler integration for `Live feed`.
- Inline lightweight report/timeline drawer in Studio without reintroducing multi-view clutter.
