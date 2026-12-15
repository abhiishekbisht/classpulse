# ClassPulse — QA Bug Tracker

| ID | Module | Severity | Summary & Root Cause | Files Modified | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| **BUG-01** | `bulk_import.py` | **P1** | Corrupted `.xlsx` or binary `.csv` caused unhandled `BadZipFile`/`ET.ParseError`/`UnicodeDecodeError` HTTP `500` crash. Wrapped in `ValueError` for clean `422`. | `classpulse/bulk_import.py` | `test_corrupted_xlsx_and_binary_csv_return_422_not_500` | **FIXED & VERIFIED** |
| **BUG-02** | `reports.js` | **P1** | Exception review dialog sent `review_notes` (plural) instead of `review_note` (singular), silently dropping reviewer notes. | `classpulse/static/js/reports.js` | Code verified + E2E | **FIXED & VERIFIED** |
| **BUG-03** | `server.py` / `.venv` | **P1** | `ws://.../ws/monitor/{id}` returned `404` because `websockets` was missing from `.venv` and `Monitor`/`LiveFeed` registered `channels` asynchronously in worker thread. Installed `websockets` and added 1s channel-registration wait. | `classpulse/server.py` | Live Chrome E2E (`0` WS console errors) | **FIXED & VERIFIED** |
| **BUG-04** | `studio.js` | **P2** | `onSessionComplete` fetched `/report` before `lifecycle === "COMPLETED"`, causing `409 Conflict` when stopping live feed. Gated on `st?.lifecycle === "COMPLETED"`. | `classpulse/static/js/studio.js` | Live Chrome E2E (`BAD_RESPONSES: []`) | **FIXED & VERIFIED** |
| **BUG-05** | `reports.js` | **P2** | `Consolidated PDF` and `Consolidated CSV` links did not include active date/classroom/faculty filters. Synced `href` query params in `loadData()`. | `classpulse/static/js/reports.js` | Live Chrome E2E (`faculty=Prof` check) | **FIXED & VERIFIED** |
| **BUG-06** | `base.html` | **P3** | Missing favicon caused `/favicon.ico` `404` console error on every page load. Added inline SVG `<link rel="icon">`. | `classpulse/templates/base.html` | Live Chrome E2E (`CONSOLE_ERRORS: []`) | **FIXED & VERIFIED** |

*(Also resolved immediately prior in `8c5c4fd` and `c826fdd`: Demo Mode stale-cookie reload loop in `classpulse/auth.py`, `fps_preset` schema mismatch in `studio.html`, and Start Analysis double-click guard in `studio.js`.)*
