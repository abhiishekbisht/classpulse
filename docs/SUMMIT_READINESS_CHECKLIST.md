# Technical Summit Readiness Checklist

- [x] Permitted external classroom videos downloaded & SHA-256 inventoried (`MIT OCW`, `OUC-CGE`, `EVENT-CLASS`; `601 MB`, `17 GiB` free).
- [x] Leak-free session-disjoint `development` (`11` clips) and `held_out` (`9` clips) evaluation verified.
- [x] Real `E02` + `yolo11n` inference executed on Apple Silicon `mps` (`18.1–32.8` FPS, `556.3 MB` peak RSS).
- [x] Decision coverage raised from `62.57%` to `94.17%` (held-out) / `96.94%` (dev) with low false confirmations (`3` held-out, `0` dev).
- [x] `hybrid_e` (`640px @ 5 FPS`) wired into `Monitor`, `StartRequest`, and Live Monitor UI selector.
- [x] Continuous VisionTrack-style H.264 annotated MP4s and 3-panel side-by-side comparison generated and visually verified.
- [x] Playwright + Google Chrome E2E QA passed (`0` console errors, `0` HTTP 5xx, `1440×900`, `1280×800`, `390×844` + full real-video `mit_a1.mp4` MPS neural workflow & annotated MP4 export).
- [x] Full regression suite passing (`245/245`) and JS syntax verified (`node --check web/app.js`).
