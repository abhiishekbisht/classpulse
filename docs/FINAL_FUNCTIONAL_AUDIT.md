# ClassPulse AI — Final Functional Audit & Traceability Matrix

**Baseline:** `437aeae` | **Recovery Branch:** `recovery/pre-eval-437aeae` | **Date:** 2026-12-18

## 1. Confirmed Defects Resolved
| Defect | Root Cause | Modified Files | Fix | Regression Test | Browser Result |
| --- | --- | --- | --- | --- | --- |
| **Calibration displays `Uncalibrated` after Save** | `_classroom_dict()` returned raw `calibration_json` without `calibrated`/`calibration_status`, while `classrooms.js` checked `r.calibration?.calibrated`. | `classpulse/classroom_timetable.py`, `classpulse/static/js/classrooms.js` | Added authoritative `_calibration_status()` (`calibrated`, `partially_calibrated`, `uncalibrated`) on backend and wired badge in `classrooms.js`. | `test_calibration_persistence_and_partial_status` | **PASS** (`Calibrated` badge persists after reload) |
| **Dated Lecture `schedule_id: Field required · occurrence_date: Field required`** | `timetable.js` called `api.createOccurrence` (`/api/timetable/occurrences`) instead of `api.createSchedule` (`/api/timetable/schedules`) for Dated Lectures. | `classpulse/static/js/timetable.js` | Routed Dated Lectures to `api.createSchedule({ schedule_kind: "dated", schedule_date })` with clean client validation & double-submit lock. | `test_dated_lecture_and_recurring_scheduling_without_schedule_id` | **PASS** (Algorithms scheduled on `Fri 18 Dec`) |
| **Timetable `schedules?classroom_id=%5Bobject%20Object%5D`** | `timetable.js` passed `{ classroom_id: roomId }` to `api.listSchedules(classroomId)`. | `classpulse/static/js/timetable.js` | Passed string `roomId \|\| ""` to `api.listSchedules`. | Verified in server logs | **PASS** |
| **Freshly uploaded video returned `409` on playback/monitor** | `POST /api/recordings/upload` left new recordings `pending` until `/validate` was called; `studio.js` played/started before validating. | `classpulse/static/js/studio.js` | Added automatic `api.validateRecording(rec.id)` right after upload when `processing_status !== "validated"`. | Verified on fresh `classpulse_eval` DB | **PASS** (`100%` analysis + PDF) |
| **`/admin/users` row actions (`Edit`, `Reset PW`, `Revoke`, `Disable`) failed silently** | `admin_users.js` passed `Number(btn.dataset.id)` (`NaN`) for UUID string IDs. | `classpulse/static/js/admin_users.js` | Passed string `btn.dataset.id` and compared `String(u.id) === String(id)`. | Verified in `admin_users.js` | **PASS** |
| **Overly complex evaluation login & `login.js` `evaluationMode` override** | Mandatory TOTP MFA in eval mode; `ensureCsrf()` returned string causing `login.js` to overwrite `dataset.evalMode`. | `classpulse/auth.py`, `classpulse/api/auth.py`, `classpulse/api/pages.py`, `classpulse/templates/login.html`, `classpulse/static/js/login.js`, `classpulse/server.py` | Added isolated loopback-only `CLASSPULSE_EVALUATION_MODE=1`, idempotent `admin`/`superadmin` seeding, and simplified `/login` + `/admin/users`. | `test_evaluation_mode_auth_rbac_logout_and_isolation` | **PASS** |
| **Webcam tab in competition Studio** | Legacy webcam tab & `getUserMedia` handlers remained in Studio. | `classpulse/templates/studio.html`, `classpulse/static/js/studio.js`, `classpulse/api/pages.py` | Removed Webcam UI/JS handlers; `/studio/webcam` redirects `307` to `/studio/upload` while keeping shared `WebcamInferenceManager` for RTSP. | `test_webcam_removed_from_studio_and_redirects` | **PASS** |

## 2. Functional Traceability Matrix
| Page | Action | Frontend Handler | Backend Endpoint | Status |
| --- | --- | --- | --- | --- |
| `/login` | Sign in (`admin`/`superadmin`) | `login.js` submit | `POST /api/auth/login` | **PASS** |
| `/login` | Fill evaluation credentials | `login.js` `[data-fill-user]` | — | **PASS** |
| `/admin/users` | Create / Edit / Reset PW / Revoke / Disable | `admin_users.js` | `POST/PUT /api/admin/users*` | **PASS** |
| `/studio/upload` | Upload, validate, play, analyze, timeline, PDF/MP4 | `studio.js` | `POST /api/recordings/upload`, `/validate`, `/api/monitor*` | **PASS** |
| `/studio/live-feed` | Connect RTSP, start/stop/disconnect | `studio.js` | `POST /api/live-feed/*` | **PASS** |
| `/studio/webcam` | Direct access | — | `GET /studio/webcam` (`307` → `/studio/upload`) | **Intentionally Removed** |
| `/classrooms` | Create / Edit / Delete / Search / 6-Zone Calibrate | `classrooms.js` | `/api/classrooms*` | **PASS** |
| `/timetable` | Dated & Recurring Schedule / Filter / Week Nav / Import | `timetable.js` | `/api/timetable/*` | **PASS** |
| `/reports` | Filter, Inspect, Review, Consolidated PDF/CSV | `reports.js` | `/api/exception-reports*`, `/api/lecture-history*` | **PASS** |
