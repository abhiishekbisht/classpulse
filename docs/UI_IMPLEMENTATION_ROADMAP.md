# ClassPulse Studio 3.0 — UI Implementation Roadmap

## Phase 1 (Completed)
- Created standalone design tokens ([web/tokens.css](file:///Users/datalynx/Downloads/classpulse_starter/web/tokens.css)) and Studio workspace ([web/studio.html](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.html), [web/studio.css](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.css), [web/studio.js](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.js)) served at `/`.
- Preserved the full 10-view Operations Console ([web/index.html](file:///Users/datalynx/Downloads/classpulse_starter/web/index.html)) at `/legacy` during migration.
- Connected `Upload video` end-to-end to `/api/recordings/upload`, `/api/recordings/{id}/validate`, `/api/timetable`, `/api/monitor` (`hybrid_g`), `/api/monitor/{id}/detections`, and `/api/monitor/{id}/export-annotated-mp4`.
- Left `Live feed` and `Webcam` AI inference explicitly disabled/marked pending in Phase 1 (browser webcam preview only).

## Phase 2 (Future — Pending Approval)
- Live RTSP stream ingestion & frame sampler integration for `Live feed`.
- WebRTC / chunked frame inference pipeline for `Webcam` if required.
- Inline lightweight report/timeline drawer in Studio without reintroducing multi-view clutter.
