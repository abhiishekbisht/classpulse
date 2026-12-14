# ClassPulse 1.0.0 — Functional Repair & QA Report

**Date:** 2026-12-14  
**Target:** Production FastAPI + React SPA at `http://127.0.0.1:8000`

## 1. Repaired Defects & Root Causes

| Area | Issue | Root Cause | Fix | Status |
|---|---|---|---|---|
| **Short-duration & Playback** | Playback appeared limited to 5 FPS; short videos failed `15/30` FPS presets | `Monitor.recording()` slept to match 1x timestamps; `InferenceProfile` restricted `sampling_fps` to `{2,5,10}`; overlay only updated at `~4 Hz` `timeupdate` | Removed artificial sleeps for lookahead processing; expanded `InferenceProfile` to `{2,5,10,15,30}`; added `Adaptive (10 FPS)` default + `60 Hz` `requestAnimationFrame` + `interpolateDetections()` | **PASS** |
| **Annotated SSE Visualization** | `Start analysis` did not show live progressive bounding boxes or progress | Backend emits `event: frame` & `event: complete`, while `StudioPage.jsx` only listened to `onmessage` & `snapshot`; `box_xyxy` was also ignored | Subscribed to `event: frame` & `event: complete` in `StudioPage.jsx`, supported `box_xyxy` + `bbox` + `xyxy`, and synced live `detectionsTimeline` | **PASS** |
| **Timetable Lecture Creation** | `[object Object]` error on submit; dated schedules appeared under recurring rules | `TimetablePage.jsx` posted dated lectures to `/api/timetable/occurrences` (`OccurrenceCreateRequest` expects `schedule_id`), triggering FastAPI `422` detail array serialized as `[object Object]` | Formatted FastAPI `422` detail arrays in `api.js`; routed both dated (`schedule_kind: "dated"`) and recurring (`schedule_kind: "recurring"`) creation through `createSchedule`; filtered recurring table to `schedule_kind === "recurring"` | **PASS** |
| **Classroom Calibration** | Clicking `Calibrate` did not scroll/focus workspace cleanly | Missing `ref` scroll/focus and `scroll-margin-top` for sticky `56px` header; nested `room.calibration` polygons not read | Added `calSectionRef` with `scrollMarginTop: "72px"`, reduced-motion-aware `scrollIntoView`, accessible focus, and `room.calibration` polygon loading | **PASS** |
| **Report Export UI & Dark Inputs** | Inconsistent export actions; `reviewExceptionReport` payload mismatch; browser autofill/date picker styling | `api.js` sent `{ decision, notes }` instead of `{ review_status, review_note }`; missing reusable export component and `color-scheme: dark` | Created `ReportExportBar.jsx` (View report modal, PDF/CSV/JSON, Annotated MP4), fixed `reviewExceptionReport` & `timetableImport` contracts, added `color-scheme: dark` and `-webkit-autofill` rules | **PASS** |
| **Upload & Mobile Nav** | `403 Confirm permitted local test footage`; `/undefined/validate`; hamburger visible on desktop & mobile nav on right | `upload_recording` required `permitted_local_test`; `StudioPage.jsx` read `uploaded.recording_id` instead of `uploaded.recording?.id`; `.btn` overrode `.mobile-menu-btn` | Removed redundant `permitted_local_test` 403 gate (preserving origin/path/size/disk guards), fixed `uploaded.recording?.id`, hid `.mobile-menu-btn` at `>= 901px`, and added `side="left"` to mobile nav `Drawer` | **PASS** |

## 2. Functional QA Matrix (`http://127.0.0.1:8000`)

| Workflow | Verification Performed | Result |
|---|---|---|
| **Studio — Upload & Short Video** | Uploaded 3.0s 30-FPS MP4 in Chrome without confirmation error; validated automatically | **PASS** |
| **Studio — Analysis & Exports** | Ran `Adaptive (10 FPS)` analysis to `100%`, opened `View analysis report` dialog, exported & verified `Download annotated MP4` | **PASS** |
| **Studio — FPS Benchmark (MPS)** | Benchmarked `5 / 10 / 15 / 30` FPS on 3.0s 30-FPS source: `5 FPS` (15f, 3.68s, 4.08 FPS, 575.2 MB), `10 FPS` (30f, 1.69s, 17.74 FPS, 489.8 MB), `15 FPS` (45f, 2.32s, 19.41 FPS, 358.4 MB), `30 FPS` (90f, 3.38s, 26.60 FPS, 340.3 MB) | **PASS** |
| **Studio — Live RTSP & Physical Webcam** | UI controls, tab switching, and mocked backend unit tests verified; live physical camera / MediaMTX stream not attached in headless QA | **BLOCKED** (no live RTSP publisher or physical webcam attached) |
| **Classrooms — CRUD & Calibration** | Created `QA-*` room, clicked `Calibrate` (scrolled & focused), drew Teaching + Entrance polygons, saved, reloaded page, verified `Calibrated` persisted, deleted room | **PASS** |
| **Timetable — Dated, Overlap & Cleanup** | Scheduled dated lecture (`QA Dated Lecture`), triggered overlap conflict (`Overlapping lecture in classroom ...`, no `[object Object]`, form preserved) | **PASS** |
| **Responsive & Navigation** | Verified `1440×900`, `1024×768`, `768×1024`, `390×844`, `320×568` (zero horizontal overflow), desktop hidden hamburger, mobile left drawer (`x=0`, closes on nav/Escape), right Notifications drawer (`x=960`) | **PASS** |
| **Backend Regression Subset** | `compileall -q classpulse` + `13` tests (`test_studio32_contract.py`, `test_progressive32.py`, `test_punctuality_phase36.py`, `test_routing_and_imports_phase44.py::test_spa_routes_and_redirect`) | **PASS** |

## 3. Remaining Limitations
- MacBook M2 (640px MPS) sustains `26.60 FPS` on the `30 FPS` preset, so `Adaptive` (initially `10 FPS`) remains the recommended default.
- Live RTSP streaming and physical webcam hardware require an active MediaMTX publisher (`rtsp://127.0.0.1:8554/classroom`) and local camera device to test end-to-end.
- Independent institutional classroom accuracy remains unmeasured pending human-annotated ground truth.
