# Technical Summit Readiness Checklist

- [x] Permitted external classroom videos downloaded & SHA-256 inventoried (`MIT OCW`, `OUC-CGE`).
- [x] Development (`10` clips) and untouched held-out (`9` clips) separated cleanly.
- [x] Real `E02` + `yolo11n` inference executed on Apple Silicon `mps` with prediction caching.
- [x] Real Ultralytics `BYTETracker` (`lap==0.5.14`) integrated and evaluated.
- [x] Spatial, temporal, and posture rules evaluated via Experiments A–F.
- [x] Frozen hybrid configuration verified on held-out split (`99.15%` selective accuracy, `98.0%` FTC reduction).
- [x] Continuous VisionTrack-style H.264 annotated MP4s and 3-panel side-by-side comparison generated.
- [x] Annotated MP4 export/toggle and role factor breakdown wired into `server.py`, `web/index.html`, and `web/app.js`.
- [x] M2 `8 GB` benchmarks verified (`18.1–32.8` FPS on `mps`, `~556 MB` peak RSS).
- [x] Full regression suite passing (`244/244`) and JS syntax verified (`node --check web/app.js`).
- [ ] **Manual / Chrome Browser QA:** Enable `chrome://inspect/#remote-debugging` in Google Chrome and run live UI walkthrough on `http://127.0.0.1:8000` before summit presentation.
