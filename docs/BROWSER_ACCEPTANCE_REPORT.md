# ClassPulse AI — Package C Browser Acceptance Report

> Historical Studio 3.0 / Operations Console QA report. It documents the pre-3.1 application and is retained as an audit record. These routes and controls are no longer part of the active Studio; see [Studio 3.1 QA](STUDIO_3_1_QA.md).

**Date:** 2026-12-08  
**Branch / Starting Commit:** `main` (`aabea19`)  
**Regression Test Suite After Browser QA Fixes:** **229 ran, 229 passed, 0 failed, 0 skipped** (`5.587s`, `.venv/bin/python -m unittest discover -s tests`)  
**Syntax Check:** `node --check web/app.js` passed (`0` errors)

---

## 1. Test Environment & Isolation

1. **Process & Lock Discipline**
   - Checked ports `8000` and `8012` before launching QA. Port `8000` held the operator's existing server (`PID 40327`, runtime state `COMPLETED`); it was left completely untouched.
   - Launched an isolated temporary QA server (`private-data/qa-server/launch_qa.py`) on `http://127.0.0.1:8012` backed by an isolated workspace copy (`private-data/qa-server/root/`). `classpulse/server.py` `single_worker` exclusive `flock` (`private-data/runtime/dashboard.lock`) remained active and unbypassed.
   - After browser verification finished, the temporary QA daemon on port `8012` was terminated (`lsof -i :8012` confirmed no listener).
2. **Browser Connection**
   - Initial Chrome DevTools connection was blocked by missing `DevToolsActivePort` (`ENOENT`) and macOS TCC `EPERM`. Following user enablement of `chrome://inspect/#remote-debugging` and host file-access permissions, `chrome_devtools` MCP connected cleanly to Google Chrome (`v158`).
3. **Controlled H.264 Known-Bounding-Box Fixtures (Git-Ignored)**
   - Institutional footage (`Camera_05_Block_G_...mp4`) was **not** decoded or analyzed (only unauthorized-fixture UI/lock gates were respected).
   - Generated synthetic H.264 (`libx264`, `yuv420p`) fixtures in `private-data/qa-server/fixtures/`:
     - `qa_bbox_4x3.mp4` (`640×480`, `5 fps`, `16.0s`): absence window (`0–3s`), `TARGET A` painted at `[110, 90, 290, 390]` (`3–9s`), `TARGET B` painted at `[350, 110, 510, 410]` (`9–16s`).
     - `qa_bbox_16x9.mp4` (`1280×720`, `5 fps`, `10.0s`): `TARGET 16:9` painted at `[220, 110, 460, 590]`.
     - `qa_exam_multi.mp4` (`800×450`, `5 fps`, `8.0s`): two simultaneous painted invigilator targets.
     - `qa_upload_sample.mp4` (`320×240`, `5 fps`, `2.0s`): un-authorized sample upload test fixture.
   - All `27` PNG screenshots captured during baseline QA, post-fix verification, and final acceptance are stored privately in `private-data/qa-screenshots/` (Git-ignored).

---

## 2. Interactive & Visual Verification Across All 10 Views

| View | Verified Flows & Viewport Checks | Result |
|---|---|---|
| **1. Overview** (`#overview`) | Tested at `1440×900`, `1280×800`, and `390×844` (including mobile drawer open/close toggle). Verified `E02 Ready (mps)` pill, simulation scenarios, KPI cards, presence timeline segments, duration boxes, and `Simulation` / `Local inference` switching with zero horizontal overflow. | **PASS** |
| **2. Recordings** (`#recordings`) | Verified fixture listing with authorization badges/scopes, `#generate-blank` (`POST /api/recordings/generate-blank` -> `200 OK`, validated + previewed cleanly at `160×96`), `POST /api/recordings/upload` (`200 OK` on `127.0.0.1:8012`, remains `Authorization pending`), `422` invalid extension progress reset to `0`, `Validate` on `qa_bbox_16x9.mp4`, and H.264 preview playback/seeking (`t=5s`, `t=10s`). | **PASS** |
| **3. Live Monitor** (`#live`) | Tested `qa_bbox_4x3.mp4` (`QA-LEC-101`, `QA-LEC-103` with `+650s` offset), `qa_bbox_16x9.mp4` (`QA-LEC-102`), synthetic `On time` fixture (`SIMULATED GEOMETRY — NO VIDEO DECODED`), and persistent `#monitor-error` on `422` validation failure. Verified post-completion video seeking on `4:3` (`t=1.0s` cleared -> `t=5.0s` `[110,74,289,389]` over `[112,92,288,388]` -> `t=11.0s` `[350,94,509,409]` over `[352,112,508,408]`) and `16:9` (`1280/720` dynamic stage, `t=4.0s` `[220,94,459,589]` over `[222,112,458,588]` with zero letterbox bars). | **PASS** |
| **4. Exam Diagnostics** (`#exam`) | Verified multi-candidate separation banner, `SYNTHETIC_EXAM_FIXTURE` availability, `qa_exam_multi.mp4` execution (`2` simultaneous anonymous tracks `T0001` `91.0%` green & `T0002` `74.0%` yellow), bar chart/timeline rows, zero lecture report pollution, and JSON (`19,680 B`) / CSV (`9,057 B`) exports. | **PASS** |
| **5. Timetable** (`#timetable`) | Verified pre-seeded `QA-LEC-101` (`P1`) and `QA-LEC-103` (`P3`), period formatting (`"P1"` / `"2"` -> `P1` / `P2`, never `PP1`), adding `QA-LEC-102` (`PUT /api/timetable` `200 OK`), and persistence across hard reload. | **PASS** |
| **6. Reports** (`#reports`) | Verified `QA-LEC-103` Class Start Report (`Late start`, `10.9 min late`), Final summary, `OCCURRENCE` showing `lecture_id`, saved-frame PNG evidence previews (`640×480` natural dimensions, source timestamps, SHA-256 prefixes), JSON/CSV/HTML exports, review save persistence (`Confirm` + `"QA verified"`), `:focus-within` draft protection during polling, no desktop clipping at `1440×900` / `1280×800`, and vertically stacked mobile filters at `390×844`. | **PASS** |
| **7. Session History** (`#history`) | Verified durable session listing, lifecycle filters, and opening distinct completed sessions without cross-session state leakage. | **PASS** |
| **8. Model Evaluation** (`#evaluation`) | Verified real `E02` metrics (`Precision 94.8%`, `Recall 93.7%`, `mAP@50 96.9%`, `mAP@50-95 78.3%`, `F1 94.2%`) and explicit `Pending (F03)` independent field evaluation notice. | **PASS** |
| **9. Calibration** (`#calibration`) | Verified loading `qa_bbox_4x3.mp4` video frame onto `#cal-canvas`, drawing `teaching_zone` + `entry_exit_doorway` zones, saving configuration (`PUT /api/calibration`), and persistence after reload. | **PASS** |
| **10. Settings** (`#settings`) | Verified `/api/health` readiness output, polling interval selector (`1.5s` -> `5s`), manual refresh, and clean `390×844` layout (`scrollWidth === 390`). | **PASS** |

---

## 3. Defects Found & Fixed During Browser QA

1. **Loopback Upload Rejected Outside Port `8000` (`403`) + Stale 100% Progress Bar (`classpulse/server.py`, `web/app.js`)**
   - Hardcoded `{'http://127.0.0.1:8000', 'http://localhost:8000'}` origin checks rejected local uploads on port `8012`. Replaced with `_is_allowed_upload_origin(request)` validating same-host loopback HTTP origins across any local port, and reset `#upload-progress` to `0` on `>=300` / error / abort.
2. **16:9 Stage Letterbox Stretching & Video/Overlay Seek Desynchronization (`classpulse/session.py`, `web/app.js`)**
   - Fixed `#live-stage` and `#exam-canvas` wrapper aspect ratio to update dynamically (`${fw} / ${fh}`), added `detections` / `frame_width` / `frame_height` to `session.py` `recent_frames` (raised `maxlen` from `25` to `200`), preserved `last_frame_size` on `no_data` snapshots, and added `syncLiveOverlayToCurrentVideoTime()` wired to `onloadeddata`, `onseeked`, and `ontimeupdate` without overriding user seek positions on completed sessions.
3. **Global `Local inference` Toggle Polling `/api/session` & `/api/monitor/history` `404` Spam (`web/app.js`)**
   - Fixed `load()` in `actual` / `monitor` mode to read `GET /api/monitor` (`200 OK`) and `GET /api/history` (`200 OK`), eliminating continuous `404` polling errors and misleading empty-session error banners when completed sessions exist.
4. **Live Monitor `422` Errors Overwritten by Background Poll Loop (`web/index.html`, `web/app.js`)**
   - Added dedicated `#monitor-error` `role="alert"` element inside `#live` that persists across 1.5s background refreshes until cleared by source/slot change or a valid start.
5. **Reports Desktop Table Clipping, Missing `lecture_id`, Missing Field IDs/Names & Poll Focus Wipes (`web/index.html`, `web/styles.css`, `web/app.js`)**
   - Consolidated Reports into 8 readable columns that fit inside `1440×900` and `1280×800` (`tableScrollW === wrapClientW`), prefixed `OCCURRENCE` with `off.lecture_id`, added unique `id`/`name` attributes to dynamic review `<select>`/`<input>` controls (clearing DevTools form warnings), used `:focus-within` guard to protect active drafts during polling, and fixed mobile `.reports-filters` grid stacking.
6. **Timetable Double `PP` Prefix & Int-vs-Float Immutability False Rejection (`classpulse/occurrences.py`, `web/app.js`)**
   - Added `formatPeriod()` so `"P1"` / `"1"` both render `"P1"`; canonicalized numeric `capture_offset_seconds` comparison in `save_rows()` so `0` vs `0.0` from `TimetableEntry` float serialization no longer triggers false `422` immutability rejections when appending new occurrences.
7. **Missing UI Blank Fixture Endpoint & Favicon `404` (`classpulse/server.py`, `web/index.html`)**
   - Added `POST /api/recordings/generate-blank` and wired `#generate-blank` in Recordings; added inline SVG data-URI favicon in `web/index.html`.

---

## 4. Final Console, Network & Regression Status

- **Chrome DevTools Console Errors:** `0` on clean final sweep across Views, Recordings, Timetable, Live Monitor (`4:3` & `16:9` seek), and Reports (`1440×900`, `1280×800`, `390×844`).
- **Failed Network Requests (`>=400`):** `0` in clean final sweep.
- **Automated Test Suite (`unittest`):** Added regression tests in `tests/test_package_c.py` covering `recent_frames` detections/dimensions, same-origin loopback upload port checks + cross-origin `403`, `POST /api/recordings/generate-blank`, and timetable `save_rows()` canonicalization (`229 ran, 229 passed, 0 failed, 0 skipped`).
