# ClassPulse Studio 3.0 — Phase 2B: Real-Time Webcam AI Detection

## Overview
Phase 2B connects the Studio **Webcam** source (`web/studio.html`, `web/studio.js`) to the production **Hybrid G** inference pipeline (`classpulse/webcam.py`, `classpulse/server.py`) on Apple Silicon MPS without modifying the Studio visual system, `/legacy`, or existing uploaded-video workflows.

## Architecture & Implementation
- **Backend (`classpulse/webcam.py`):**
  - `WebcamInferenceManager` runs a single-worker bounded 1-slot frame buffer (`_in_flight` guard drops incoming frames while inference is running instead of queuing latency).
  - Reuses `LocalDetector` (`selected_teacher` E02 @ `0.35`, `yolo11n_person` @ `0.25`, `640px`, `nms_iou=0.70`, `mps`), `deduplicate_detections`, `UltralyticsByteTrackAdapter`, `TrackManager`, and `TeacherIntelligence` loaded from `configs/role_intelligence_profiles.json["profiles"]["hybrid_g"]`.
  - Never sets `role_confirmed=True` from bare webcam input without classroom context (`candidate_uncertain` / `person_only` / `none` only).
  - Resets tracker state on `start()` and `stop()` and releases references on `stop()`.
  - Never writes webcam frames or video to disk, never requests microphone audio, and performs no facial recognition or cross-session identity tracking.
- **API (`classpulse/server.py`):**
  - `POST /api/webcam/start` (rejects with `409` if `monitor.worker` or `exam_runner.worker` is alive; `POST /api/monitor` likewise returns `409` if `webcam_manager.active`).
  - `POST /api/webcam/stop`
  - `GET /api/webcam/status`
  - `POST /api/webcam/frame` (`UploadFile` JPEG capped at `2 MB`, optional `client_ts` and `seq`).
- **Frontend (`web/studio.html`, `web/studio.js`):**
  - Added `#cam-controls` (`#webcam-device` selector) and `#mirror-cam-btn` inside the existing Studio workspace.
  - Requests camera-only `getUserMedia({ video: ..., audio: false })` explicitly on user action (`Enable webcam`), enumerates camera devices (`populateCameraDevices()`), handles `NotAllowedError` (`Camera permission denied`), unavailable devices, and hardware disconnection (`track.onended`).
  - Captures frames at `5 FPS` (`200 ms` interval), scales down to `<= 640px`, drops overlapping requests via `AbortController` + in-flight guard, and renders mirrored/unmirrored bounding boxes (`#e5bc65` candidate, `#78a9e8` other person) synced to resize and `fullscreenchange`.
  - Stops all camera tracks, aborts in-flight requests, clears the overlay canvas, and calls `/api/webcam/stop` on `Stop`, `Clear`, or switching to `Upload video` / `Live feed`.

## Measured Apple Silicon (M2, 8 GB) MPS Benchmark
Measured directly via `WebcamInferenceManager.process_jpeg_bytes(..., device="mps")` at `5 FPS` source sampling (`private-data/external-testing/reports/webcam_mps_benchmark.json`):

| Clip | Frames Analyzed | Dropped | Device (T / P) | Mean Latency | Effective Max FPS | Peak RSS | Role States Observed |
|---|---:|---:|---|---:|---:|---:|---|
| `mit_a1.mp4` (30s) | 150 | 0 | `mps` / `mps` | 42.49 ms | 22.67 FPS | 553.61 MB | `candidate_uncertain`, `none`, `person_only` |
| `ouc_high_v1.mp4` (10s) | 50 | 0 | `mps` / `mps` | 32.90 ms | 26.31 FPS | 613.36 MB | `candidate_uncertain` |
