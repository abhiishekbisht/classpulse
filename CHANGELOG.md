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
