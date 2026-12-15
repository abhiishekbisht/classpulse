# ClassPulse 1.0.0 — Functional Repair & QA Report

**Date:** 2026-12-14  
**Target:** Production FastAPI + React SPA at `http://127.0.0.1:8000`

## 1. Repaired Defects & Root Causes

| Area | Issue | Root Cause | Fix | Status |
|---|---|---|---|---|
| **Short-duration & Playback** | Playback appeared limited to 5 FPS; short videos failed `15/30` FPS presets | `Monitor.recording()` slept to match 1x timestamps; `InferenceProfile` restricted `sampling_fps` to `{2,5,10}`; overlay only updated at `~4 Hz` `timeupdate` | Removed artificial sleeps for lookahead processing; expanded `InferenceProfile` to `{2,5,10,15,30}`; added `Adaptive (10 FPS)` default + `60 Hz` `requestAnimationFrame` + `interpolateDetections()` | **PASS** |
| **Annotated SSE Visualization** | `Start analysis` did not show live progressive bounding boxes or progress | Backend emits `event: frame` & `event: complete`, while `StudioPage.jsx` only listened to `onmessage` & `snapshot`; `box_xyxy` was also ignored | Subscribed to `event: frame` & `event: complete` in `StudioPage.jsx`, supported `box_xyxy` + `bbox` + `xyxy`, and synced live `detectionsTimeline` | **PASS** |
| **Live RTSP UI State** | `Start detection` & `Disconnect` stayed disabled after RTSP connected | `LiveFeedManager._status_unlocked()` returns `connection_state: "connected"`, whereas `StudioPage.jsx` checked `liveStatus?.connected` | Added `isLiveConnected` checking `["connected", "reconnecting", "no_data"].includes(liveStatus?.connection_state)` | **PASS** |
| **Studio New Upload Reset** | Clicking `New upload` retained previous session's `sessionId` and export links | `New upload` only cleared `selectedRecordingId` | Cleared `sessionId`, `snapshot`, `detectionsTimeline`, `currentDetections`, `annotatedReady`, and `playbackMode` | **PASS** |
| **Timetable Lecture Creation** | `[object Object]` error on submit; dated schedules appeared under recurring rules | `TimetablePage.jsx` posted dated lectures to `/api/timetable/occurrences`, triggering FastAPI `422` detail array serialized as `[object Object]` | Formatted FastAPI `422` detail arrays in `api.js`; routed dated & recurring creation through `createSchedule`; filtered recurring table to `schedule_kind === "recurring"` | **PASS** |
| **Classroom Calibration** | Clicking `Calibrate` did not scroll/focus workspace cleanly | Missing `ref` scroll/focus and `scroll-margin-top` for sticky `56px` header; nested `room.calibration` polygons not read | Added `calSectionRef` with `scrollMarginTop: "72px"`, reduced-motion-aware `scrollIntoView`, accessible focus, and `room.calibration` polygon loading | **PASS** |
| **Report Export UI & Dark Inputs** | Inconsistent export actions; `reviewExceptionReport` payload mismatch; browser autofill/date picker styling | `api.js` sent `{ decision, notes }` instead of `{ review_status, review_note }`; missing reusable export component and `color-scheme: dark` | Created `ReportExportBar.jsx`, fixed `reviewExceptionReport` & `timetableImport` contracts, added `color-scheme: dark` and `-webkit-autofill` rules | **PASS** |
| **Upload & Mobile Nav** | `403 Confirm permitted local test footage`; `/undefined/validate`; hamburger visible on desktop & mobile nav on right | `upload_recording` required `permitted_local_test`; `StudioPage.jsx` read `uploaded.recording_id` instead of `uploaded.recording?.id`; `.btn` overrode `.mobile-menu-btn` | Removed redundant `permitted_local_test` 403 gate, fixed `uploaded.recording?.id`, hid `.mobile-menu-btn` at `>= 901px`, and added `side="left"` to mobile nav `Drawer` | **PASS** |

## 2. Final QA Matrix (`http://127.0.0.1:8000`)

| Workflow | Verification Evidence | Result |
|---|---|---|
| **Studio — 2s Permitted Clip (`qa_2s_mit.mp4`)** | Live detections observed (`People detected > 0`), canvas bounding-box pixels verified after seeking to `1.0s` (`6,235` non-zero pixels), `Original`/`Annotated` toggle, valid downloads (`PDF 94,378 B`, `CSV 5,548 B`, `JSON duration=2.00s`, `MP4 85,450 B`) | **PASS** |
| **Studio — 14s Permitted Clip (`qa_14s_mit.mp4`)** | Analyzed `140` frames across `duration=14.01s`, `supported=57` teacher-role observations, `max_people=3`, `View analysis report` modal verified | **PASS** |
| **Studio — 3s & 13s Clips + Separated Progress** | `qa_3s_mit.mp4` (`dur=3.00s`, `30` intervals all within `[0, 3.00s]`) & `qa_13s_mit.mp4` (`dur=13.01s`, `130` frames, `56` supported); `Analysis progress` stayed `100%` during seek/replay while `Playback time` reset cleanly (`0s / 3s`); unified `Detected teacher` / `Primary candidate` / muted `person` hierarchy across progressive preview, browser canvas, and exported MP4 | **PASS** |
| **Studio — FPS Benchmark (MPS)** | `5 FPS` (15f, 3.68s, 4.08 FPS, 575.2 MB), `10 FPS` (30f, 1.69s, 17.74 FPS, 489.8 MB), `15 FPS` (45f, 2.32s, 19.41 FPS, 358.4 MB), `30 FPS` (90f, 3.38s, 26.60 FPS, 340.3 MB) | **PASS** |
| **Studio — Live RTSP (`rtsp://127.0.0.1:8554/classroom`)** | MediaMTX + FFmpeg x264 publisher connected, `Start detection` observed live neural detections (`People detected > 0`), FFmpeg interruption transitioned cleanly to `reconnecting`, stream restart reconnected (`reconnect_attempts: 2` → `connected`), `Stop` & `Disconnect` released resources (`active: False`, `connection_state: "disconnected"`) | **PASS** |
| **Studio — Physical Webcam (Chrome)** | Regular Chrome (`headless=False`) opened physical `FaceTime HD Camera`, `Start AI` produced live detections (`People detected: 2`, `Teacher candidates: 2`, `Camera health: healthy`, `2.1 / 5.0 FPS`), `Stop AI` & `Disconnect` released camera cleanly | **PASS** |
| **Imported Timetable Scheduler** | `tests/test_routing_and_imports_phase44.py` (`2 passed in 12.74s`) verified Classroom XLSX import → Timetable CSV import → `ScheduledLectureMonitor` auto-start against live RTSP stream | **PASS** |
| **Classrooms — CRUD, Calibration & XLSX Import** | Created `QA-*` room, `Calibrate` scrolled/focused, drew Teaching + Entrance polygons, saved & persisted across reload, deleted room; XLSX template download & preview verified | **PASS** |
| **Timetable — Dated, Recurring, Overlap & CSV Import** | Dated lecture created, overlap conflict rejected cleanly without `[object Object]` (form preserved), recurring weekly rule created/persisted/deleted, CSV template download & preview verified | **PASS** |
| **Responsive & Navigation** | Verified `1440×900`, `1024×768`, `768×1024`, `390×844`, `320×568` (zero horizontal overflow), desktop hidden hamburger, mobile left drawer (`x=0`, closes on nav/Escape), right Notifications drawer (`x=960`) | **PASS** |
| **Backend Regression Subset** | `compileall -q classpulse` + `13` targeted tests (`test_studio32_contract.py`, `test_progressive32.py`, `test_punctuality_phase36.py`, `test_routing_and_imports_phase44.py::test_spa_routes_and_redirect`) | **PASS** |

## 3. Remaining Limitations
- MacBook M2 (640px MPS) sustains `26.60 FPS` on the `30 FPS` preset, so `Adaptive` (initially `10 FPS`) remains the recommended default.
- Independent institutional classroom accuracy remains unmeasured pending human-annotated ground truth.

## Secure Admin Authentication & Dialog System QA (Dec 15, 2026)

| Check | Scope | Result | Evidence |
| --- | --- | --- | --- |
| Backend Security Suite (`tests/test_security_auth.py`) | Unauthenticated `401`, CSRF `403`, Super Admin mandatory TOTP MFA + replay rejection, `admin` `403` RBAC on `/api/admin/*`, last Super Admin `409` guard, logout revocation, login rate limit `429` | **PASS** (4/4) | `CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test .venv/bin/python -m unittest tests/test_security_auth.py -v` |
| Native Browser Dialog Removal | Grep across `frontend/src/` for `window.alert`, `window.confirm`, `window.prompt` | **PASS** | Replaced all 3 `window.confirm` calls in `ClassroomsPage.jsx` & `TimetablePage.jsx` with `ConfirmDialog` + `Toast` |
| React Production Build | `frontend/` Vite bundle with `/login`, `/admin/users`, `FeedbackProvider`, `AuthProvider` | **PASS** | `cd frontend && npm run build` (0 errors) |
| Chrome E2E Auth & Dialog Flow | Headless Chrome via Playwright against `http://127.0.0.1:8000`: unauth redirect `/studio` -> `/login`, TOTP MFA sign-in, `/admin/users` + Security Audit tab, `/classrooms`, sign-out | **PASS** | Zero page errors, zero native dialogs; ephemeral QA `super_admin` cleaned from primary DB after test |
| Interactive Chrome DevTools Subagent | Live attached Chrome tab check | **BLOCKED** | `DevToolsActivePort` unavailable; verified via headless Chrome Playwright instead |
