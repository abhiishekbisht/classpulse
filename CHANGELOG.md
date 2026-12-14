# Changelog

## [2.0.0-hybrid] — 2026-12-14
### Added
- Real Ultralytics `BYTETracker` adapter (`UltralyticsByteTrackAdapter`) in `classpulse/tracking.py`.
- Lightweight geometry & optional keypoint posture estimator (`PostureEstimator`) in `classpulse/posture.py`.
- Explainable non-calibrated role factor breakdown (`TeacherIntelligence.explain_candidate`) in `classpulse/intelligence.py`.
- Continuous VisionTrack-style H.264 MP4 renderer & authorized CLI (`ClassroomVideoAnnotator`, `render_authorized_recording`) in `classpulse/annotator.py`.
- Experiments A–F ablation harness + MPS prediction caching (`ml/hybrid_experiments.py`) and 7 targeted tests (`tests/test_hybrid_intelligence.py`).
- Annotated MP4 export/streaming endpoints (`/api/monitor/{id}/export-annotated-mp4`, `/api/monitor/{id}/annotated-mp4`) and Video Studio UI controls (`web/index.html`, `web/app.js`).
- External testing, optimization, benchmark, and summit documentation under `docs/`.

### Fixed
- Prevented `new_track_thresh=0.10` from spawning spurious noise tracks in `ml/hybrid_experiments.py`.
- Scoped `spatial_support_term` in `explain_candidate()` to `temporal_spatial` mode so diagnostic hints never alter baseline/temporal role decisions.
- Fixed HUD font scaling and normalized/pixel box coordinate handling in `classpulse/annotator.py`.
- Fixed `StartRequest.profile` handling in `classpulse/server.py`, `#download-annotated-link` visibility in `web/index.html`, same-frame candidate deduplication in `classpulse/tracking.py`, and wired `hybrid_e` (`640px @ 5 FPS`) into `classpulse/monitor.py`.

## [3.0.0-phase2b] — 2026-12-14
### Added
- `WebcamInferenceManager` and `WebcamMetrics` in `classpulse/webcam.py` for single-worker bounded-buffer local Hybrid G inference (`E02` + `yolo11n` + `ByteTrack` on `mps`) without disk recording or bare-webcam teacher confirmation.
- Webcam API endpoints (`POST /api/webcam/start`, `POST /api/webcam/stop`, `GET /api/webcam/status`, `POST /api/webcam/frame`) with `409` mutual-exclusion lock in `classpulse/server.py`.
- Studio webcam device selector (`#webcam-device`), mirror toggle (`#mirror-cam-btn`), `5 FPS` JPEG capture, disconnect/permission-denied handling, and mirrored/fullscreen overlay synchronization in `web/studio.html` and `web/studio.js`.
- Regression tests in `tests/test_webcam_phase2b.py` and Phase 2B documentation (`docs/UI_PHASE_2B_WEBCAM.md`, `docs/WEBCAM_QA_REPORT.md`).

## 3.1 — Studio cleanup and PostgreSQL

- Removed the Advanced console from the active application and deleted the old dashboard frontend.
- Simplified recording analysis to run without timetable or lecture-occurrence metadata.
- Replaced active SQLite application persistence with PostgreSQL, SQLAlchemy, and Alembic.
- Added recordings, analysis sessions, observations, and annotated-output metadata schema.
- Added local test footage confirmation and preserved previous institutional restrictions with a denylist.
- Kept live feed and webcam AI explicitly unimplemented.

## Studio 3.2 — 2026-12-14

- Session-scoped progressive neural JPEG previews, bounded renderer and live/fast modes.
- E02 + YOLO11n person + Ultralytics ByteTrack video pipeline; explicit unreviewed candidate labels.
- Focused analysis reports, timestamped evidence, PDF/CSV/JSON and annotated MP4 exports, persisted-session recovery.
- Restriction-specific upload errors, measured M2 benchmarks and independent-evaluation limitations.
