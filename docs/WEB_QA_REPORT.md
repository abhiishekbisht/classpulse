# Web QA Report

## Automated Browser QA (Playwright + Google Chrome Binary, Port `8012`)
Executed against `http://127.0.0.1:8012` using `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome` with an isolated Playwright context (primary Chrome profile untouched).

- **Console errors:** `0` (`[]`)
- **HTTP 5xx errors:** `0` (`[]`)
- **UI bug caught & fixed during QA:**
  1. `StartRequest` in [classpulse/server.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/server.py) referenced undefined `payload` on `POST /api/monitor` (HTTP 500) -> fixed to `request.profile` + `Monitor.recorded_baseline(..., profile_id=...)` supporting `hybrid_e`, `baseline`, `fps_5`, `fps_10`.
  2. `#download-annotated-link` in [web/index.html](file:///Users/datalynx/Downloads/classpulse_starter/web/index.html) was visible before export due to `.btn { display: inline-flex }` overriding `[hidden]` -> fixed with `style="display:none"` until export completes.
- **Verified Interactive Flows:**
  - All 10 views navigated cleanly (`overview`, `recordings`, `live`, `exam`, `timetable`, `reports`, `history`, `calibration`, `evaluation`, `settings`).
  - Uploaded `mit_a1.mp4` via file input and generated controlled blank fixture on Recordings.
  - Selected `Experiment E · 640px 5 FPS (Selected)` (`hybrid_e`) on Live Monitor, started monitoring, verified `#export-annotated-btn`, `#toggle-annotated-btn`, `#live-role-factors`, and reload persistence (`banner_after_reload` intact).
  - Verified responsive layouts with `overflow_1280 = false` and `overflow_390 = false`.
- **Captured Screenshots (`private-data/external-testing/reports/screenshots/`):**
  - `qa_1440_overview.png`, `qa_1440_recordings.png`, `qa_1440_monitor.png`, `qa_1440_calibration.png`, `qa_1440_reports.png`, `qa_1280_monitor.png`, `qa_390_mobile.png`.
  - **Real-Video E2E Workflow (`mit_a1.mp4` upload → authorize → validate → `hybrid_g` MPS inference [`300` frames, `32.75 FPS`, `555.5 MiB` RSS] → seek `15.0s` [`T0010 93.1%`] → export & toggle annotated MP4 → reports):** `real_01_uploaded.png` through `real_06_reports.png` (`0` console errors, `0` HTTP 5xx errors).
  - **Bug fixed during real-video E2E:** Replaced undefined `api(...)` call in `export-annotated-btn` handler with `fetch(...)` and updated `#live-role-factors` on video seek in [web/app.js](file:///Users/datalynx/Downloads/classpulse_starter/web/app.js).
- **JS & Backend Checks:** `node --check web/app.js` (`exit 0`), `245/245` unit/API tests passing. Temporary QA server on port `8012` stopped cleanly.
