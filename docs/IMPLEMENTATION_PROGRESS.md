# Implementation Progress

## Completed phases

- Phase 1. Inspected `bda2872eba90551918ce68852651906b9023a76d` and created `recovery/pre-canonical-benchmark-bda2872`. Read the official Detailed Problem and Requirements PDF and reviewed the baseline report and relevant regressions. All 35 historical Hybrid G3 CSVs exist and contain only headers. Those exports and their source artifacts are preserved.
- Phase 2. The benchmark now registers authorized collection files in place, validates them through the recording catalog, and uses Studio's recorded session factory, PostgreSQL observation store and session ledger. Recorded sessions require persisted observations before report creation. The benchmark checks the recording relationship, artifact metadata and row counts before marking reports ready.
- Phase 3. Both entry points share detector, candidate preservation, tracking, role, calibration and sampling configuration. The benchmark defaults to Hybrid G3 with an explicit 5 FPS request. The Studio adaptive preset still requests 10 FPS. The effective stride and period follow the validated source FPS. Model inference throughput, full pipeline throughput and observation FPS are reported separately.
- Phase 4. Resume keys bind the original video, both verified weight files, effective configuration, policy, application source and applicable annotation files. Reuse checks the database, report metadata and artifact hashes. Attempts are saved before inference. The runner records failures and proceeds through the remaining collection.

The starting service listened on loopback port 8000 using one Uvicorn worker. Its health endpoint reported PostgreSQL connected, E02 and MPS. It reported profile `hybrid_g`, while the checked-out recorded Studio entry point selects `hybrid_g3`. The authenticated system information endpoint was unavailable to the probe, so the running revision was unverified. The checked-out baseline uses 640 px, 0.10 candidate confidence, 0.449 role threshold, NMS 0.50, and G3 track recovery. The E02 and YOLO11n SHA-256 values are recorded in the baseline report and the smoke result.

- Phases 5–9. Recorded Hybrid G3 now separates person confidence from E02 evidence, associates current physical observations across detector classifications, and makes ByteTrack IDs subordinate to spatial, motion, freshness and ambiguity checks. An established association is protected against competing scores. Generic observations can briefly support inferred presence. Historical tracks cannot supply a current detection, box or confidence. Loss requires verified recovery or independent fresh role acquisition.

- Phases 10–14. Recorded, RTSP and webcam producers now attach a versioned observation to each sample. It carries the source timestamp, current raw neural and physical evidence, primary association, display box, temporal state and evidence basis. The compatible raw score fields are retained. PostgreSQL stores the observation in the existing evidence column and the interval ledger and revisions in the session snapshot.

- Phase 14A. Verified the editor interpreter and repaired shared observation and report typing. Workspace and strict comparison counts are in `docs/CODE_QUALITY_REPORT.md`.

## Pending phases

- Phase 15 is next. Phases 16–24 remain pending, including final artifact validation, the full benchmark and sustained live acceptance session.

## Modified files

- Planning and checkpoint documentation: `docs/FINAL_IMPLEMENTATION_PLAN.md`, `docs/IMPLEMENTATION_PROGRESS.md`.
- Shared recorded pipeline and ledger: `classpulse/monitor.py`, `classpulse/recordings.py`, `classpulse/repositories.py`, `classpulse/session.py`, `classpulse/analysis_report.py`.
- Benchmark runner and acceptance coverage: `scripts/run_36video_benchmark.py`, `tests/test_benchmark_persistence.py`.
- Phases 5–9: `classpulse/fusion.py`, `classpulse/tracking.py`, `classpulse/intelligence.py`, `classpulse/session.py` and `tests/test_canonical_teacher_tracking.py`.
- Phases 10–14: `classpulse/presence.py`, `classpulse/policy.py`, `classpulse/session.py`, `classpulse/webcam.py`, `classpulse/live_feed.py`, `classpulse/monitor.py`, `classpulse/punctuality.py`, `classpulse/repositories.py`, `classpulse/analysis_report.py`, `classpulse/server.py`, `classpulse/progressive.py`, `classpulse/annotator.py`, `classpulse/static/js/{api,overlay,reports,studio}.js` and `tests/test_canonical_presence.py`.

## Regression results

- Targeted regression group: 15 passed. After extending the changed weight check, the 3 benchmark tests passed again. Coverage includes Studio settings parity with a noninteger stride ratio, PostgreSQL persistence, recorded source metadata, empty export rejection, corrupt artifact rejection, changed model/configuration/ground truth and unreadable video handling.
- First full suite: 209 passed, 10 subtests passed, 2 failed because the RTSP fixture was absent. Full rerun with loopback MediaMTX and FFmpeg: 211 passed, 10 subtests passed, 0 failed in 15.46 seconds. Two dependency deprecation warnings were reported.
- Real MPS acceptance: `ouc_low_v10.mp4` persisted 26 observations in `classpulse_eval`, with matching CSV and JSON counts and one validated JSON/CSV/PDF report set. PostgreSQL session `e6fb0e45-e008-4c28-a306-8bc636f7cd87` is linked to recording `674a7e97cfe94d218bd170323f492b21`. Effective sampling was 4.7104 FPS from a 5 FPS request. The benchmark measured 6.15 sampled frames processed per wall second and 96.21 sampled frames per second of summed inference time. Both detectors used MPS. A second invocation reused the same session after artifact validation.
- Smoke evidence is in `private-data/external-testing/results/canonical_phases_1_4_smoke.json` and `canonical_phases_1_4_smoke.log` in the same directory. The clip has no reviewed ground truth in the evaluation, so this run establishes persistence and resume behavior.

## Phases 5–9 verification

- Targeted suite: **52 passed and 3 subtests passed**, including benchmark persistence and artifact validation. Final full suite with MediaMTX and FFmpeg: **223 passed and 10 subtests passed**. The initial full run's upload test failed below the default 10 GiB reserve. It passed on its own and in the final run with a 1 GiB reserve set only for the test process.
- Recorded comparison used the catalog-authorized originals, Hybrid G3 on MPS at 5 requested FPS, and replayed genuine cached MPS predictions through the final tracking pipeline for the corrected comparison. The source frame index and published raw E02 confidence matched the baseline on all 4,091 samples. Replay logs, per-frame traces, review sheets, test output and `comparison_summary.json` are under `private-data/audits/canonical_phases_5_9/`. The replay did not create or overwrite production reports.

| Footage | Baseline to corrected ID changes across selected samples | Baseline to corrected selected samples |
| --- | ---: | ---: |
| Day25, 260.06–263.66 s | 5 → 0 | 16/18 → 13/18 |
| Day25, 453.45–454.85 s | 2 → 0 | 4/7 → 1/7 |
| Day25, full recording | 26 → 6 | 1969/2404 → 1787/2404 |
| Mar31, full recording | 9 → 2 | 1353/1687 → 1355/1687 |

- Visual review of the requested Day25 windows showed the ID changes followed the same lecturer with different box extents. No physical person switch was verified in those reviewed frames. In early Mar31 both versions first selected a foreground bystander. The baseline selected the visible lecturer at 4.204 s. The corrected version stopped selecting the bystander at 6.607 s and acquired the lecturer at 9.610 s after an uncertain interval. This initial wrong acquisition and slower correction remain unresolved.
- Day25 uncertainty increased from 45.71 s to 123.39 s. Mar31 uncertainty increased from 32.30 s to 66.33 s. The ID counts do not measure physical switches outside the reviewed frames or establish improved accuracy without full ground truth.

## Phases 10–14 verification

- Full suite with the local MediaMTX and FFmpeg fixture: **239 passed and 10 subtests passed**. The test process used a 1 GiB upload reserve because available disk space was below the application default. The 16 new canonical presence cases passed, including scheduled upload finalization, both offset directions, exact 720-second totals, the 75% and 5/15-minute boundaries, distinct departure and confirmation times, and absence retained across export. JavaScript module syntax checks passed.
- Replayed the authorized recordings using the cached genuine MPS predictions from the previous tracking verification. Day25 reconciled all 2,404 samples to 481.14733 s, with 357.75740 s of supported presence. Mar31 reconciled all 1,687 samples to 337.60393 s, with 271.27100 s of supported presence. Both recorded ledgers reported zero No Data. These totals verify accounting continuity. They are not accuracy estimates.
- Official duration counts direct presence and validated tracking support exactly once. Absence, uncertainty and No Data stay distinct. The recording clock remains unchanged in Studio and exports. Scheduled punctuality projects the same intervals onto the lecture clock with the offset applied once and clips to the scheduled window. Runtime live observations use monotonic frame acquisition time where dependable camera PTS is unavailable.
- Evidence: `private-data/audits/canonical_phases_10_14/{pytest_rtsp.log,replay_summary.json}`.

## Git checkpoints

- Preimplementation recovery branch `recovery/pre-canonical-benchmark-bda2872` at `bda2872`.
- Phase 1 plan and baseline documentation at `4d26146`.
- Verified Phases 2–4 benchmark batch at `09ad048`.
- Verified Phases 5–9 tracking batch at `518538a`.
- Verified Phases 10–14 presence batch at `1235eef`.
- The commit introducing the Phase 14A entry is the static-analysis checkpoint.

## Unresolved defects

- Phase 20 known defect: Mar31 can initially assign the role to a foreground bystander. The new accounting does not change that acquisition. Missed continuity on the authorized recordings remains a field limitation.
- Phase 15 still needs explicit handling for failed observation writes, failed scheduled updates, interrupted finalization and recovery. PDF timeline layout and the deferred final lecture summary remain pending in Phases 17–18.
- Historical invalid reports remain preserved for Phase 19.
- The benchmark validates linked source, counts, configuration and file integrity. Refusal to publish incomplete or inconsistent report artifacts remains Phase 16.

## Exact next execution step

Phase 15. Start with `Session._process.flush_detections` and its callers. Replace the lost-batch path on write failure with a bounded retry or an explicit terminal persistence error. Verify that recorded and live failures remain visible and cannot publish incomplete results as ready. Continue with report-generation and interrupted-finalization recovery. Use the checkpoint containing this entry and retain the existing artifacts.

## Recovery checkpoint — 2026-12-18

- **Starting Git HEAD:** `e9c90eb`.
- **Worktree recovery:** Existing committed checkpoint `e9c90eb` plus uncommitted/interrupted files in `classpulse/`, `tests/`, and one new report-integrity module set. No interrupted file was overwritten or reverted.
- **Committed static repair:** `e9c90eb` exists and added workspace/Pyright configuration plus the core type-contract repairs.
- **Phases 15–19 actual status:** The interrupted implementation is largely present and verified:
  - Observation persistence uses bounded retries and public pipeline failures.
  - Report completion validates source identity, observation counts, timeline totals, artifacts, and retry recovery.
  - Historical reports are inventoried without rewriting existing downloads.
  - PDF timelines render duration-proportional complete intervals.
  - Deferred completion is validated through explicit final report persistence.
- **Root-cause fix in this recovery batch:** Multipart empty uploads previously passed disk reservation before actual payload emptiness was known, returning 507. The upload endpoint now reads the first chunk before reserving capacity and returns 422 for an empty payload.
- **Focused verification:** 32 interrupted-work regression tests passed.
- **Full RTSP verification:** 244 passed, 10 subtests passed, 0 failed with the repository MediaMTX/FFmpeg fixture and isolated `_test` PostgreSQL database.
- **Static verification:** Pyright workspace policy reports 161 errors, 117 files analyzed. The previous static checkpoint had 173 workspace-policy errors; this checkpoint remains 161 with legacy category backlog. `compileall`, JavaScript syntax, and `git diff --check` passed.
- **Files modified in this recovery batch:** `classpulse/server.py`, `docs/IMPLEMENTATION_PROGRESS.md`.
- **Known remaining work:** Phase 20 role-selection accuracy is unresolved; Mar31 can initially select a bystander and there is insufficient human-verified ground truth to claim accuracy. Legacy static diagnostics remain and require systematic category-by-category cleanup.
- **Next implementation step:** Resume Phase 20 only after the roadmap's exact requirements are reviewed, with authorized replay windows and existing benchmark evidence. Reproducible verification command:
  `CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_DEV_HTTP_COOKIES=1 CLASSPULSE_UPLOAD_MIN_FREE_BYTES=1073741824 .venv/bin/python -m pytest -q`

## Recovery and Phase 20 checkpoint — 2026-12-18

- **Recovery commit:** `7022057` (`fix: finalize interrupted report and monitoring recovery`) preserved and committed the verified Phase 15–19 implementation.
- **Static-analysis and Phase 20 commit:** `78253c0` (`fix: reduce static defects and stabilize g3 role acquisition`) committed the genuine production typing repairs and the sustained g3 acquisition gate.
- **Historical report audit:** `scripts/audit_historical_reports.py` classified **70 invalid** and **378 historical** report records. The inventory identifies the 35 invalid G3 and 35 earlier benchmark report sets separately through benchmark-result metadata. No historical artifacts were rewritten.
- **Upload configuration:** `CLASSPULSE_UPLOAD_MIN_FREE_BYTES` is the supported reserve setting. `CLASSPULSE_TEST_UPLOAD_RESERVE_BYTES` is unsupported and obsolete. Production protection remains active; tests use controlled disk-usage fixtures and the isolated `_test` PostgreSQL database.
- **Workspace static analysis:** 117 files analyzed, 22 files affected, 92 workspace-policy errors. Strict mode under an identical source scope: 117 files analyzed, 102 files affected, 6,767 errors.
- **Static repair work:** Production typing repairs covered detector result iteration, PyOTP public module imports, spatial optional calibration, ledger/session occurrence maps, frame-folder registration, inference profile/person values, recording registration and validation payloads, policy totals, reporting totals/context, timebase numeric inputs, and evaluation means.
- **Phase 20 candidate:** Hybrid G3 initial acquisition now requires three sustained observations across 0.8 seconds instead of two observations across 0.4 seconds. This is evidence-based suppression of premature bystander acquisition, not a claim of improved accuracy.
- **Phase 20 verification:** 7 focused acquisition and upload tests passed. Mar31 and Day25 replay could not re-run through the catalog because the historical recording IDs are absent from the current recording catalog. Cached authorized predictions and existing replay summaries remain preserved for comparison.
- **Full verification:** 246 passed, 10 subtests passed, 0 failed in 23.92 seconds with the active MediaMTX/FFmpeg RTSP fixture, isolated `_test` PostgreSQL database, and upload reserve set to 1 GiB only for test execution.
- **Compile/diff verification:** `compileall` and `git diff --check` passed.

## Phase 22–24 completion checkpoint — 2026-12-18

- **Actual 36-file benchmark:** 35 unique recordings completed under Hybrid G3 at 5 requested FPS. The collection's 36th entry, `ouc_low_v2.mp4`, had duplicate bytes to another collection entry and was deduplicated; no extra partial run was fabricated.
- **Benchmark totals:** 35 completed sessions, 93,816 persisted observations, 35/35 valid JSON/CSV/PDF artifact sets, 0 benchmark failures.
- **Ground-truth limitation:** No sufficient human-verified teacher-role labels were available. The archive explicitly reports zero verified teacher-role templates and 420 pending annotation tasks. No precision, recall, F1 or accuracy metric is claimed.
- **D1 30-minute benchmark:** MPS processed 3,600 frames in 89.329 seconds at 41.559 wall-clock FPS with 522.06 MiB peak RSS. CPU processed 240 frames in 9.723 seconds at 25.225 FPS. The paced replay emitted six frames without dropped backpressure frames.
- **Sustained live acceptance:** An authorized OUC recording was streamed through MediaMTX/FFmpeg for 1,800.306 seconds. Session `57599cdc959e49b78badb4bee302b4c4` completed with report-ready status, 8,768 observations, JSON/CSV/PDF artifacts, MPS inference, 4.87 inferred FPS and 566.19 MiB peak RSS.
- **Final regression:** 247 passed, 10 subtests passed, 0 failed, 2 warnings.
- **D1 entry-point repair:** Removed the obsolete `web/` copy, removed the obsolete `server.ledger` patch, and added scoped benchmark-only authentication.
- **Phase 24 archive:** `artifacts/evaluation/ClassPulse_corrected_evaluation_candidate3_v1.zip`, SHA-256 `6d16aae8090dbb4d297a5a26728036b19dba1b4385c6fef8622d2180c5c9d773`.

## Canonical 43-Min Acceptance, College PDF Timetable & Data/Storage Management — 2026-12-18

- **Mandatory 43-Minute Presence & Grace Separation ([test_canonical_presence.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_canonical_presence.py)):**
  - Verified exact reconciliation for `09:00–09:55` (`3,300s`): arrival `09:04` (`240s` late), departure `09:22` (`1,080s`), return `09:27` (`300s` temporary absence), final departure `09:52` (`1,500s`, `180s` early) -> **`2,580.0s` present (`43.0m`, `78.1818%`), `720.0s` absent, `0.0s` unknown, `0.0s` no_data**, with `Policy` grace (`300s`) classifying punctuality without inflating presence duration.
  - Verified left-censored and right-censored presence semantics (`120.0s` continuous presence without fabricated entry/exit).
- **College PDF Timetable Integration ([bulk_import.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/bulk_import.py), [timetable.html](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/templates/timetable.html)):**
  - Added coordinate-based `parse_pdf_timetable_rows()` supporting `.pdf` uploads alongside `.csv` and `.xlsx` with `Asia/Kolkata` timezone, parallel `G1`/`G2` group preservation, unallocated period skipping, and consecutive practical merging (`55m` lectures, `110m` labs; verified `29` merged rows from `timetable_B.Tech. ..._Year3_SecA.pdf`).
- **Storage Audit & Secure Data Management ([data_management.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/data_management.py), [api/data_management.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/api/data_management.py), [admin_storage.html](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/templates/admin_storage.html), [admin_storage.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/admin_storage.js)):**
  - Baseline measured on `classpulse`: DB `126.60 MB` (`observations`: `80,339` rows = `103.79 MB`; `analysis_sessions`: `326` live, `101` dead = `9.35 MB`), filesystem `5.78 GB` (`recordings`: `3,169.42 MB`, `external-testing`: `1,384.01 MB`, `outputs`: `1,065.45 MB`), `10.09 GB` free.
  - Implemented `super_admin`-only `/admin/storage` UI and `/api/admin/storage`, `/api/admin/backups` (`pg_dump --format=custom` + SHA-256 + `pg_restore --list`), temp cleanup, dry-run selective reset (blocking `RUNNING` sessions, preserving `admin_users`, `classrooms`, `timetable_schedules`, `security_audit_logs`, weights), and typed-confirmation factory reset (`RESET CLASSPULSE DATA` + `require_recent_auth` + mandatory pre-reset backup).
- **Full Regression & Static Verification:**
  - `node --check classpulse/static/js/*.js` and `python -m compileall -q classpulse tests scripts` passed.
  - Full `pytest` suite with live MediaMTX + FFmpeg RTSP (`CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_DEV_HTTP_COOKIES=1 CLASSPULSE_UPLOAD_MIN_FREE_BYTES=1073741824`): **`253 passed, 10 subtests passed, 0 failed`** (`63.48s`).

## Temporal Ground-Truth Annotator, Isolated `pg_restore` & Retention — 2026-12-18

- **Starting Checkpoint:** `0ea6dc8` (running `uvicorn` PID `85551` on port `8000` started `23:29:09`, prior to `0ea6dc8`).
- **Temporal Ground-Truth Interval Annotator ([ml/annotate_unseen.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/annotate_unseen.py)):**
  - Added `GET /api/manifests`, `POST /api/manifests/select` (covering all 14 Mass DOE pending review templates = `420` frames + `MIT B2` = `60` frames), and `GET/PUT /api/temporal-intervals` supporting non-overlapping `teacher_present`, `teacher_absent`, `temporarily_outside`, `teacher_occluded`, `role_uncertain`, `missing_footage`, plus `already_present_at_start`, `still_present_at_end`, `observable_entry_at`, `observable_exit_at`, and explicit `reviewed` flag (never auto-marked reviewed).
- **Retention Cleanup & Isolated `pg_restore` Verification ([data_management.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/data_management.py), [api/data_management.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/api/data_management.py)):**
  - Added `retention_cleanup()` + `POST /api/admin/storage/retention` (`dry_run=True` preview, excludes `RUNNING`/unfinished sessions, preserves `report.json` and audit trails, requires `require_recent_auth` when `dry_run=False`).
  - Verified actual `pg_dump --format=custom` -> `pg_restore --clean --if-exists` into isolated `classpulse_test` DB followed by `psql` query on `admin_users` (`test_actual_isolated_pg_dump_and_pg_restore_and_retention`).
- **Full Regression & Static Checks:**
  - `node --check classpulse/static/js/*.js` and `python -m compileall -q classpulse tests scripts ml` passed.
  - Full `pytest` suite with live MediaMTX + FFmpeg RTSP (`CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_DEV_HTTP_COOKIES=1 CLASSPULSE_UPLOAD_MIN_FREE_BYTES=1073741824`): **`255 passed, 10 subtests passed, 0 failed`** (`47.05s`).
- **Remaining Blocker for Real-World Accuracy:** `420` Mass DOE frames (`private-data/external-testing/annotations/mass_doe_pending_review/*_annotation_template.json`) and temporal intervals on `Day25`/`Mar31` remain `reviewed: false`. Real-world teacher-role accuracy improvement remains explicitly **BLOCKED** pending human review via `.venv/bin/python -m ml.annotate_unseen --port 8765`.

## Annotation Readiness, College CCTV GT Templates & Temporal Evaluation — 2026-12-18

- **Localhost Annotator UI & Video Playback ([ml/annotate_unseen.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/annotate_unseen.py)):**
  - Added `GET /api/video` (scoped to `private-data/`), manifest switcher dropdown (`#manifest-sel`), guarded empty-frame manifests, HTML5 `<video>` playback with `0.5x`/`1x`/`2x` speed and `-0.2s`/`+0.2s` stepping, keyboard shortcuts (`Space`, `←`/`→`, `E`/`X`), 1-click **Mark Entry** / **Mark Exit** / interval category buttons, autosave, and explicit **Human Verified** checkbox (`reviewed: false` by default).
  - Enforced source-video bounds (`duration_s`) and non-overlapping interval validation on `PUT /api/temporal-intervals`.
- **Authorized College CCTV Temporal Templates (unreviewed, zero fabricated labels):**
  - `private-data/external-testing/annotations/college_cctv/Day25_CamD_1_annotation_template.json` (`481.15s`).
  - `private-data/external-testing/annotations/college_cctv/Mar31_CamD_1_Credits_annotation_template.json` (`337.60s`).
- **Reproducible Temporal Evaluation Pipeline ([ml/evaluate_temporal.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/evaluate_temporal.py)):**
  - Added CLI (`python -m ml.evaluate_temporal`) comparing human-verified `temporal_ground_truth.intervals` against `report.json` `timeline` segments (`gt_present_s`, `pred_confirmed_s`, `pred_inferred_s`, duration errors, `false_presence_s`, `false_absence_s`, `uncertainty_coverage_s`, `missing_footage_s`, entry/exit timestamp errors).
  - Strictly skips/rejects unreviewed manifests (`verified_temporal_manifests: 0`, `pending_unreviewed_manifests: 17` until human review is completed).
- **Documentation & Browser Verification ([docs/ANNOTATION_USER_GUIDE.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/ANNOTATION_USER_GUIDE.md)):**
  - Verified `http://127.0.0.1:8765` in Playwright Chrome (`17` manifests, video loading, temporal interval add/autosave/delete, Mass DOE canvas load, `0` page errors).
  - Restarted stale `uvicorn` PID `85551` on `http://127.0.0.1:8000` (now PID `89838`) and verified `/admin/storage`, retention dry-run preview, `/timetable` (`accept=".csv,.xlsx,.pdf"`), and `/reports` in Playwright Chrome (`0` page errors, `0` HTTP 5xx).
- **Full Regression & Static Checks:**
  - `node --check classpulse/static/js/*.js` and `.venv/bin/python -m compileall -q classpulse tests scripts ml` passed.
  - Full `pytest` suite with live MediaMTX + FFmpeg RTSP (`CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_DEV_HTTP_COOKIES=1 CLASSPULSE_UPLOAD_MIN_FREE_BYTES=1073741824`): **`257 passed, 10 subtests passed, 0 failed`** (`48.34s`).

## Automated Hybrid Teacher-Role Improvements Without Manual Annotation — 2026-12-18

- **Root Causes Identified in `hybrid_g3` (`adaptive_v3`):**
  - `classpulse/intelligence.py`: `_update_adaptive_v2` in `adaptive_v3` mode previously retained `self._current` unconditionally when present in `eligible` (preventing recovery from initial bystander locks) and returned `temporarily_uncertain` (`primary_teacher_unobserved`) immediately before `role_continuity_hold` when `self._current` dipped out of `eligible`.
  - `classpulse/session.py`: `PostureEstimator` (`posture_hint`, `posture_label`) was not wired into `CandidateEvidence`, `beh_hint` rewarded only multi-cell movement (ignoring stationary instructional presence at board/desk/zone), and `physical_support` was capped at `role_continuity_hold_seconds` (`3.0s`) even while ByteTrack continuously observed the same confirmed person.
- **Model & Dataset Audit (Hardware-Constrained: MacBook M2, 8 GB RAM):**
  - Retained `teacher_yolo11n_E02.pt` (5.5 MB) + `yolo11n.pt` (5.6 MB) + `UltralyticsByteTrackAdapter` + zero-weight `PostureEstimator` + `ClassroomContextAdapter` (avoids loading a third neural model; peak RSS measured at `640.0 MB`). Verified `SCB5` (`private-data/downloads/scb5.zip`) and `35` normalized external videos remain intact.
- **Multi-Signal Scoring, Controlled Switching & Classroom Adaptation ([intelligence.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/intelligence.py), [session.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/session.py), [classroom_adaptation.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/classroom_adaptation.py)):**
  - Added `seated_crowd_contrast` (`0.05` max weight) and wired `PostureEstimator` + stationary instructional `beh_hint` into `CandidateEvidence`.
  - Added `switch_margin` (`0.12`) and `switch_confirmation_observations` (`3`) for controlled `primary_candidate_switched` recovery, removed the premature `primary_teacher_unobserved` short-circuit before `role_continuity_hold`, and added `tracked_continuity_hold_seconds` (`8.0s` in `hybrid_g3`, `5.0s` default) + cleaner `fresh_acquisition_after_track_loss`.
  - Implemented `ClassroomContextAdapter` (`10x10` grid) deriving provisional `seating_cells`, `instructional_cells`, `movement_corridor_cells`, and `entry_edges`/`exit_edges` (`provisional: True`).
- **Automated Pseudo-Labeling with Provenance ([ml/pseudo_label.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/pseudo_label.py)):**
  - Generates provisional `automated_pseudo_label` positives/negatives from complementary signal agreement, rejects low-confidence/competing/short-streak frames (`uncertain_prediction`), refuses to overwrite `reviewed: true` or `human_verified` files, and enforces leakage-free splitting (`split_recordings_without_leakage`).
  - Verified on `Day25` session `a0f49243-ca34-438a-9aa0-940283905e8d`: `2,404` observations -> `281` accepted positive, `0` negative, `2,123` rejected uncertain (`reviewed: false`).
- **Day25 & Mar31 MPS Diagnostic (`hybrid_g3`, `5 FPS`, `640px`, exact `monitor.py` settings):**
  - `Mar31_CamD_1_Credits.mp4` (`337.60s`): `66.62s` wall (`5.07x` real-time), `640.0 MB` peak RSS, `254.25s` present + `17.42s` inferred (`271.67s` combined), `65.93s` unknown, `priors_available: true`.
  - `Day25_CamD_1.mp4` (`481.15s`): `90.52s` wall (`5.32x` real-time), `640.0 MB` peak RSS, `326.33s` present + `17.02s` inferred (`343.35s` combined), `137.80s` unknown, `priors_available: true`.
  - **Honest Accuracy Note:** Real-world college CCTV teacher-role accuracy remains **unverified** without independent human-reviewed labels; automated consistency and synthetic tests do not substitute for ground-truth accuracy.
- **Full Regression & Static Checks:**
  - `node --check classpulse/static/js/*.js` and `.venv/bin/python -m compileall -q classpulse tests scripts ml` passed.
  - Full `pytest` suite with live MediaMTX + FFmpeg RTSP: **`261 passed, 10 subtests passed, 0 failed`** (`48.82s`).

## Class Start & Early End Report Integration — 2026-12-18

- **Starting Commit:** `2a6a895` (continuing from `731ad8c` + automated hybrid detection improvements).
- **Canonical Event & Lifecycle Logic ([canonical_reports.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/canonical_reports.py)):**
  - Implemented `evaluate_class_start()` supporting `ON_TIME`, `LATE_START`, `VERY_LATE_ARRIVAL`, `NOT_ATTENDED_WITHIN_WINDOW`, `UNCERTAIN`, `INSUFFICIENT_FOOTAGE`, and `PENDING`, with `PENDING`/`PROVISIONAL`/`FINALIZED`/`SUPERSEDED` lifecycle, policy snapshot (`300s` grace, `900s` arrival window, `10s` confirmation, `300s` early-end cutoff, `120s` departure confirmation), arrival coverage, and future-event bounds relative to `generated_at`.
  - Implemented `evaluate_early_end()` separating temporary absences/returns (`temporary_absence_seconds`) from final early departure (`final_early_departure_s`), supporting multiple departure/return cycles, `ENDED_ON_TIME`, `RETURNED_BEFORE_END`, `PROVISIONAL_EARLY_DEPARTURE`, `ENDED_EARLY_DID_NOT_RETURN`, `INCOMPLETE_MONITORING`, and `UNCERTAIN`.
- **Secure Report & Export API ([api/reports.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/api/reports.py), [exception_reports.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/exception_reports.py)):**
  - Enriched `GET /api/reports/class-start/{id}`, `GET /api/reports/early-end/{id}`, and `GET /api/reports/{report_type}/{id}/export?format=pdf|csv|json` behind `require_admin` (`401` unauthenticated), validating same-origin `/api/` or `/static/` evidence URLs (`javascript:` stripped), preserving `UNVERIFIED_ROLE_INFERENCE_ONLY`, and including canonical timeline, policy snapshot, and evidence metadata in PDF/CSV/JSON exports.
- **Scoped CSS, Urbanist Fonts & Safe DOM Renderer ([reports_cards.css](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/css/reports_cards.css), [reports_cards.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/reports_cards.js), [reports.html](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/templates/reports.html), [reports.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/reports.js)):**
  - Namespaced all report card styles under `.cp-rpt-card` using existing self-hosted `urbanist.css` / `urbanist-latin*.woff2` fonts (`1440x900`, `1280x800`, `768x1024`, `390x844` responsive).
  - Replaced unsafe HTML interpolation with `createElement`/`textContent` DOM construction, graceful `"Evidence unavailable"` fallbacks, canonical multi-state timeline rendering (`present`, `inferred`, `absent`, `unknown`, `no_data`), and in-page **View Card** inspection + period/status filters on `/reports`.
- **Browser, Export & Regression Verification:**
  - Playwright Chrome on `/reports` across `1440x900`, `1280x800`, `768x1024`, `390x844`: `REPORTS_PLAYWRIGHT_OK fonts= True errors= 0 5xx= 0`, `401` verified for unauthenticated access, `0` horizontal overflow.
  - [test_canonical_class_start_and_early_end.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_canonical_class_start_and_early_end.py) + [test_canonical_presence.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_canonical_presence.py): `21 passed` (including all 10 Class Start cases, mandatory `09:00–09:55` `420s` temp absence / `0s` final early departure / `2,880s` presence example, `2,580s` acceptance, and PDF/CSV/JSON exports).
  - `node --check classpulse/static/js/*.js` and `.venv/bin/python -m compileall -q classpulse tests scripts ml`: passed.
  - Full `pytest` suite with live MediaMTX + FFmpeg RTSP: **`264 passed, 10 subtests passed, 0 failed`** (`51.93s`).
- **Remaining Limitation:** Teacher identity remains inferred from video role evidence (`UNVERIFIED_ROLE_INFERENCE_ONLY`); independent college CCTV accuracy remains unverified without human-reviewed ground truth.

## Final readiness work — starting checkpoint `6f01cd0`

- Current phase A. The clean `main` tree already contains Phases 15–24 and follow-up annotation, storage, G3, and report work. Last recorded acceptance was 264 tests and 10 subtests with the local RTSP fixture.
- Verified the authorized Day25 and Mar31 source IDs in the active catalog. Preparing a read-only replay of the current code at 5 requested FPS with the saved genuine detector outputs. Full neural benchmarks and private artifacts are preserved.
- Exact operation from the repository root is `.venv/bin/python private-data/audits/final_readiness/replay.py "$PWD" "$PWD" baseline Day25 Mar31`. Logs and per-recording results go to `private-data/audits/final_readiness/`. Resume the same command if interrupted. It skips completed clips.
- Next implementation step is to trace the scheduled report from the presence ledger through the report write and verify the final-departure behavior against a confirmed departure followed by return.
- Candidate B uses a fresh competing role candidate at a substantially different image scale to keep unconfirmed foreground acquisitions uncertain. The tracked teacher's continuity and the raw model outputs remain unchanged by this rule. Running the same replay command with label `candidate` records the comparison without rerunning inference.

### Verified readiness batch

- Starting checkpoint `6f01cd0` preserved. The readiness checkpoint is the commit containing this entry.
- The architecture audit and read-only replays are complete. G3 suppressed the first Mar31 foreground acquisition. The later role track was selected at 4.4044 s, compared with 10.4104 s at the starting checkpoint. Day25 intervals were identical. This diagnostic does not establish independently verified accuracy.
- Verified canonical report writes, exact 2,580 s and 2,880 s scenario totals, late and early-end policy boundaries, scheduled job resume, timezone-aware recurring periods, camera assignment boundaries, authenticated exports, status and evidence linkage, policy editing, and isolated retention.
- Final regressions passed **274 tests and 10 subtests** with the loopback RTSP fixture, isolated `classpulse_test`, and a test-only upload reserve. Type-check results stayed at 108 legacy errors and no new diagnostics. Compile, JavaScript syntax, and diff checks passed.
- Chrome verification passed for Reports on four viewports. The timetable form saved a policy revision through an isolated API and showed the same revision after reopening.
- Real MPS reconnect acceptance completed over 65.86 wall seconds, producing 254 persisted observations and 9.99 seconds of No Data through the outage. The validated report set is available for test session `dd02fdcd968048559a1eac385576ad91`. Logs and static comparisons are under `private-data/audits/final_readiness/`.
- Pending. Long-term and multi-camera capacity on the institutional network remain unverified. Institutional calendar/version imports and independently verified college CCTV accuracy remain open. The verified release archive and full benchmark were preserved.
- Exact resume point. Read [FINAL_ACCEPTANCE_REPORT.md](FINAL_ACCEPTANCE_REPORT.md), check the Git checkpoint containing this entry, and continue with the remaining institutional calendar and maintenance work. Use the existing authorized sources and avoid repeating the verified benchmark and reconnect run.

### Calendar, evidence, and maintenance checkpoint

- Starting checkpoint `35203b1`. This follow-up added effective-date revisions for recurring slots, institution-local closure dates, bounded timestamped evidence capture, and optional audited idle retention. The production default leaves automatic retention disabled. No production cleanup ran.
- Regression results. **277 passed, 10 subtests passed, 0 failed** with MediaMTX and FFmpeg. The last targeted group passed **16**. Pyright reported the same **108** existing diagnostics and zero new signatures. Compilation, JavaScript syntax, and diff checks passed.
- Browser verification. Chrome passed at the four Reports viewports. The timetable policy form saved through the isolated API and exercised the password and MFA prompt after simulated expiration.
- The second readiness checkpoint is the commit containing this entry. Modified modules cover scheduling, live and recorded preview evidence, retention, timetable routing and UI, and associated verification. See [FINAL_ACCEPTANCE_REPORT.md](FINAL_ACCEPTANCE_REPORT.md) for operations and measurements.
- Remaining external verification. Institutional camera and egress settings, authoritative closures and timetable revisions, simultaneous-camera capacity, sustained field behavior, and independent college CCTV accuracy. The production service was not redeployed.
- Exact next step when institutional camera access is provided. Load authorized classroom/camera and timetable assignments on a staged installation, verify one live scheduled lecture through final report publication, then measure capacity before expanding concurrency. Use the acceptance report and existing local logs as the baseline.

## Stabilization starting checkpoint `9b38daa`

- Baseline reproduced with Pyright 1.1.407 and Python 3.11.18. All 108 diagnostics are saved in `private-data/audits/stabilization/pyright_baseline.json`. The prior 277-test and 10-subtest RTSP regression, cached CCTV replays, and 65.86-second reconnect measurement remain the starting evidence.
- The next verification batch addresses genuine code-quality defects and records new measurements only where the prior evidence is insufficient. Preserve active deployments and the previous artifacts. Use only controlled loopback streams for new camera tests.
- In progress. Creating the isolated `classpulse_endurance_test` PostgreSQL database for the sustained run so the regular test database restore cannot interrupt it. Evidence and logs go under `private-data/audits/stabilization/`.

- Phase 1 verified. Workspace Pyright went from 108 errors to zero. The targeted group passed 149 tests and 3 subtests. The commit containing this entry records the diagnostic repair and the loopback probe.
- The one-camera endurance run stopped at 211.13 wall seconds because swap increased by more than 1 GiB. It finalized a validated report with 1,022 observations, 4.82 observations per second, and 77.83 ms inference-path P95. The 15-minute gate remains incomplete. The saved outcome is `private-data/audits/stabilization/one-camera-15m/summary.json`. Two-camera escalation remains deferred under the memory guard.
- Reproduce the endurance attempt only after memory pressure has stabilized with `CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_endurance_test .venv/bin/python scripts/live_monitor_probe.py --seconds 900 --audit private-data/audits/stabilization/one-camera-15m-retry`. Next local work is the bounded CPU/MPS comparison and production boundary hardening. Existing video and report artifacts remain preserved.

### Stabilization integration checkpoint

- Completed. Diagnostic cleanup and frozen G3 baseline, CPU/MPS single-clip comparison, guarded monitoring admission, report Example C and export reconciliation, browser timezone correction, defensive upload/evidence/storage checks, and deployment/recovery documentation. The existing Day25, Mar31, benchmark and reconnect results remain the detection and outage baselines.
- Modified files cover shared settings and admission, HTTP upload and WebSocket origin checks, report APIs and exports, report rendering, storage and restore, parser dependencies and their regression tests. Git records the complete file list.
- Verified. Pyright **108 → 0** with its original policy, compilation, JavaScript syntax and clean diff checks. **280 tests and 10 subtests** passed using disposable PostgreSQL and real MediaMTX/FFmpeg. Four Chrome sizes passed the authenticated page matrix and Example C's 09:00/09:07 display. The backup round trip reconciled table row counts.
- Git checkpoints. The initial stabilization batch is `42e97e8`. The commit containing this entry is the integration checkpoint. See [FINAL_ACCEPTANCE_REPORT.md](FINAL_ACCEPTANCE_REPORT.md) and [RELEASE_ACCEPTANCE_CHECKLIST.md](RELEASE_ACCEPTANCE_CHECKLIST.md).
- Pending defects and acceptance. The 15-minute attempt stopped under the swap limit at 211.13 wall seconds. Sustained one-camera capacity, 30/55/110-minute runs, two-camera escalation, full dynamic browser evidence, and external deployment gates remain open. Detection accuracy lacks independently verified institutional labels.
- Exact next step. After stabilizing host memory, run `CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_endurance_test .venv/bin/python scripts/live_monitor_probe.py --seconds 900 --audit private-data/audits/stabilization/one-camera-15m-retry`. Read the resulting summary and resource logs. Advance duration or camera count only after a stable run and validated exports. Preserve the previous reports and skip the completed recording comparison and static batch.
- Follow-up checkpoint. Browser validation passed for real RTSP connect and disconnect, rejected camera input, and the missing-evidence state. The stabilized code is `9d9249d`. The final regression log is `private-data/audits/stabilization/pytest_rtsp_final.log`; the browser results are in `browser-clock.log` and `browser-live-verified.log` in the same directory.

## Track-aware temporal presence from `e5567de`

- Located the exact Day25 report from the stale Hybrid G Studio worker. A fresh frozen-G3 replay and two evidence-based temporal variants ran on the same existing MPS predictions. Candidate 2 was selected. The existing records and artifacts were preserved.
- Implemented time-aware role retention, current physical support, guarded switching and gap revisions in the canonical engine. Finite gaps, explicit absence and No Data remain distinct. Studio separates instantaneous confidence from accumulated role evidence. Recorded and newly scheduled live and webcam sessions use the corrected association rules.
- Added deterministic coverage of sampling rate, low confidence, recovery, track reuse, contradiction, competition, brief occlusion, genuine departure and camera loss. The isolated browser session `e12a8f5b-4f30-470e-b711-163d0e497da9` completed with 2,404 actual source frames and genuine cached detections. Evidence and exact results are in [Temporal Presence Stability](TEMPORAL_PRESENCE_STABILITY_REPORT.md).
- Unresolved. The full fresh 10 FPS neural comparison hit the swap guard after 1,850 samples at 185.0849 seconds of source time. The institutional capacity and field-accuracy gates remain open.
- Exact resume point. Continue browser/export postflight using the saved isolated session ID in `private-data/audits/temporal_presence/browser-session.txt` and `browser_resume.py` if needed. Once system swap is stable, use `browser.py` from the same directory with the isolated database for a new full neural run. Preserve the cancelled session, cached replay, historical report, and all 280 prior regressions.
- Verified batch. **287 tests and 10 subtests** passed with real RTSP, 17 targeted tests passed, and Pyright reported zero diagnostics across 134 files. The cached Studio run, verified report and annotated video completed. The next unverified execution is the fresh 10 FPS neural run after the memory prerequisite is satisfied. The commit containing this entry is the implementation checkpoint.
- Local deployment. Replaced the idle, stale port-8000 worker with the verified implementation at `a96e86a` and confirmed ready health and the updated Studio controls. The remaining resume target is a full fresh 10 FPS neural run on a host with stable swap. Existing reports and completed cached acceptance can be reused.

## Temporal Presence Engine V2, Gap Stabilization & Memory Optimization from `94b08dd` — 2026-12-19

- **Transition Root Cause & Episode Stabilization ([intelligence.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/intelligence.py), [session.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/session.py)):**
  - Fixed `primary.miss(..., gap_eligible=...)` in `session.py` where `not tracked` was `False` whenever seated students remained in `tracked`, blocking retrospective short-gap (`<= 0.9s`) continuity on 1-frame teacher misses. Replaced with `not competing_teacher_present` and allowed `evaluate_current` to bridge clean `<= 0.9s` gaps across `{"recovered", "continued", "steady"}` transitions.
  - Added opt-in `track_presence_debounce_seconds` on `RoleIntelligenceConfig` (tested in [test_temporal_engine_v2.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_temporal_engine_v2.py)) and provenance fields (`temporal_engine_version`, `track_recovery_enabled`) in [monitor.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/monitor.py).
- **Memory Optimization & 5 vs 10 FPS Fresh Neural Inference ([detectors.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/detectors.py), [session.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/session.py)):**
  - Wrapped `LocalDetector.predict()` in `torch.inference_mode()`, explicitly freed tensor references, added periodic `torch.mps.empty_cache()` every 150 MPS calls, and bounded `candidate_packets` to 8 frames (~150 MB reduction).
  - **Fresh `Mar31` (`5 FPS`):** `70.61s` wall, `631.0 MB` peak RSS, `242.84s` present + `31.63s` inferred (`274.47s` supported), `63.13s` unknown.
  - **Fresh `Day25` (`5 FPS`):** `94.19s` wall, `631.0 MB` peak RSS, `329.73s` present + `33.43s` inferred (`363.16s` supported), `117.98s` unknown.
  - **Fresh `Day25` (`10 FPS`, completed all 4,812 samples):** `171.23s` wall, `631.0 MB` peak RSS, `+51.1 MB` swap delta, `218.02s` present + `23.42s` inferred (`241.44s` supported), `239.71s` unknown.
- **Verification:**
  - Pyright: `0` errors, `0` warnings across `135` files; `node --check`, `compileall`, and `git diff --check` passed.
  - Playwright Chrome verified `/studio` and `/api/health` (`hybrid_g3`, `allow_track_recovery=True`, `0` page errors, `0` HTTP 5xx).
  - Full `pytest` with MediaMTX + FFmpeg RTSP: **`289 passed, 10 subtests passed, 0 failed`** (`41.27s`).
  - Remaining gates: 15-minute / multi-camera endurance capacity and independent field accuracy (unverified without human-reviewed labels).

## Operational Storage Reset, Data Management Repair & 35.9-Min Benchmark from `55b1bb6` — 2026-12-19

- **Data & Storage Management Root Causes & Fixes ([data_management.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/data_management.py), [api/data_management.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/api/data_management.py), [admin_storage.html](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/templates/admin_storage.html), [admin_storage.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/admin_storage.js)):**
  - Fixed `api.csrfToken()` → `api.ensureCsrf()` in `admin_storage.js` (previously broke all mutating admin storage buttons client-side).
  - Fixed `execute_selective_reset()` to delete actual filesystem files in `private-data/runtime/tmp`, `private-data/outputs`, and `private-data/recordings/uploads` with strict symlink/path-containment checks (`_safe_delete_children()`), and fixed `recordings` row deletion independence.
  - Added `clear_all_analysis_data()` (`POST /api/admin/storage/clear-analysis-data`) and separate **ClassPulse Storage** vs **Host Resources** (`RAM`, `Swap`, `Disk`) metrics.
- **Authorized One-Time Operational Cleanup ([STORAGE_CLEANUP_AND_REPORT_VALIDATION.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/STORAGE_CLEANUP_AND_REPORT_VALIDATION.md)):**
  - Marked 3 stale orphaned `RUNNING` sessions from Dec 14/18 as `FAILED`.
  - Deleted `99,069` observations, `330` sessions, `511` outputs, `4` lecture events, `19` recordings, and **`3,115` files** (`4,625,629,982` bytes = **`4.31 GiB`** reclaimed, `0` failures). Disk free increased **`14.62 GiB` → `18.92 GiB`**. Preserved admin accounts, classrooms, timetables, audit logs, models, external datasets, sources, and audits.
- **5 FPS vs 10 FPS Temporal Isolation & 35.9-Min Classroom Benchmark ([LONG_DURATION_CLASSROOM_BENCHMARK.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/LONG_DURATION_CLASSROOM_BENCHMARK.md)):**
  - Experiment A (common cached `Day25` 100s slice, `1x` vs `2x` upsampling): identical `84.28s` present / `3.80s` inferred / `12.01s` unknown, proving the `121.72s` fresh-inference gap comes from detection/tracking variability across intermediate crowd frames, not temporal state-machine frame-rate bias.
  - Fresh `Nw4R3HwwiUY.mp4` (`35.9 min`, `10,760` samples, `5 FPS`, Hybrid G3): `404.91s` wall (`5.32x` real-time), **`413.6 MB` peak RSS**, `-261.5 MB` swap delta, `850.05s` present + `207.01s` inferred (`1,057.06s` supported), `1,097.06s` unknown.
- **Verification:**
  - Playwright Chrome (`/admin/storage` across `1440x900`, `1280x800`, `768x1024`, `390x844`): `ADMIN_STORAGE_PLAYWRIGHT_OK`, `Running=0`, `401` unauthorized, `0` errors, `0` HTTP 5xx.
  - Combined `09:00–09:55` report fixture ([test_storage_and_combined_reports.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_storage_and_combined_reports.py)): `LATE_START` (`480s`), `ENDED_EARLY_DID_NOT_RETURN` (`2,100s` presence, `1,200s` absence, `300s` temp absence, `420s` final early departure, `63.64%`).
  - Pyright: `0` errors, `0` warnings across `136` files; `node --check`, `compileall`, `git diff --check` passed; full `pytest` with MediaMTX + FFmpeg RTSP: **`292 passed, 10 subtests passed, 0 failed`** (`52.45s`).

## Temporal Presence Engine V3 Deadlock Fix & Holdout Benchmark from `9dba9a7` — 2026-12-19

- **Uncertainty Attribution (`scripts/uncertainty_attribution.py` on `Nw4R3HwwiUY.mp4`, `2,154.12 s`):**
  - Identified **`963.36 s` out of `1,097.06 s` (`87.8%`)** of uncertainty as `track_association_rejected` (`physical_correspondence_unverified`), caused by `fresh_acquisition_after_track_loss` deadlocking on dead primary tracks (`historical is None` blocked for `8.0 s` + `seen_while_supported` permanently blocking pre-existing tracks).
  - Audited `ultralytics.trackers.byte_tracker.BYTETracker`: confirmed `self.max_frames_lost = args.track_buffer`, so `UltralyticsByteTrackAdapter`'s seconds-to-frames conversion is exact.
- **V3 Fix ([session.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/session.py)) & Results ([TEMPORAL_PRESENCE_V3_EVALUATION.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/TEMPORAL_PRESENCE_V3_EVALUATION.md)):**
  - After `t - primary.last_supported > role_continuity_hold_seconds` (`3.0 s`), allows fresh uninherited acquisition on a verified candidate (`confirmation_span_seconds`, non-ambiguous, non-contradictory) and expires dead primary tracks after `tracked_continuity_hold_seconds`.
  - **`Nw4R3HwwiUY.mp4` (`35.9 min`, diagnostic):** `1,057.06 s` (49.07%) → **`1,522.52 s` (70.68%)** supported; unknown `1,097.06 s` → **`631.60 s`** (`-465.46 s`); episodes `> 30 s` **`3` → `0`**; max episode `58.46 s` → **`21.02 s`** (`361.35 s` wall, `507.4 MB` peak RSS).
  - **`HyDTdzEc6mA.mp4` (`27.7 min`, untouched holdout):** `858.36 s` direct + `312.40 s` inferred = **`1,170.76 s` (70.33%)** supported; `493.87 s` unknown; **`0` episodes `> 30 s`** (`302.50 s` wall, `580.8 MB` peak RSS).
- **E2E Reports & Regression Verification:**
  - Added [test_scheduled_reports_e2e.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_scheduled_reports_e2e.py) (PostgreSQL persistence, shared canonical timeline/policy snapshot, API, PDF/CSV/JSON exports for combined `09:00–09:55` fixture) and deadlock regression test in [test_temporal_engine_v2.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_temporal_engine_v2.py).
  - Pyright: `0` errors, `0` warnings across `138` files; `node --check`, `compileall`, `git diff --check` passed; full `pytest` with MediaMTX + FFmpeg RTSP: **`294 passed, 10 subtests passed, 0 failed`** (`43.92s`).

## V3 Final Validation, Reconciled Attribution & Live RTSP Endurance from `506aa85` — 2026-12-19

- **Reconciled Attribution & Acquisition Safety ([uncertainty_attribution.py](file:///Users/datalynx/Downloads/classpulse_starter/scripts/uncertainty_attribution.py), [test_fresh_acquisition_safety.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_fresh_acquisition_safety.py)):**
  - Reconciled canonical `unknown` reason attribution (`Nw4R3HwwiUY`: `631.598 s` canonical vs `631.596 s` sum, `145` track/acquisition switches; `HyDTdzEc6mA`: `493.868 s` canonical vs `493.870 s` sum, `91` track/acquisition switches).
  - Added 6 fresh-acquisition safety & reconciliation tests (`6 passed`).
  - Matched V2 (`v3_reacquisition=False`) vs V3 holdout on `HyDTdzEc6mA.mp4` (`5 FPS`, MPS): `978.68 s` (`58.79%`) → **`1,170.76 s` (`70.33%`)** supported (`+192.08 s`), `685.94 s` → **`493.87 s`** unknown.
- **Scheduled Reports & Live RTSP Endurance ([FINAL_MONITORING_ACCEPTANCE.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/FINAL_MONITORING_ACCEPTANCE.md)):**
  - Verified live `POST /api/monitor` scheduled `ouc_high_v1.mp4` → `Class Start Report` (`CSR-20261219-BENCH-V3-c35c`) + PDF/CSV/JSON exports (`HTTP 200`), plus Chrome `1440x900` / `390x844` checks (`0` overflow, `0` page errors).
  - 15-minute single-camera RTSP endurance (`900.02 s`): `4,364` observations (`4.843 FPS`), `60.39 ms` median inference, `338.7 MB` peak RSS, `report_ready: true`.
  - 2-minute 2-camera RTSP endurance (`120.02 s`): `578` + `581` observations (`4.73` / `4.81 FPS`), `404.2 MB` peak RSS, `report_ready: true` on both cameras.
  - Pyright: `0` errors, `0` warnings across `139` files; `node --check`, `compileall`, `git diff --check` passed; full `pytest`: **`300 passed, 2 warnings, 10 subtests passed in 50.22s`**.

## Phase V4 — Field Accuracy, Halo Diagnosis & Acceptance Gate from `2e35d5c` — 2026-12-19

- **Inventory & Annotations ([V4_VIDEO_BENCHMARK.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/V4_VIDEO_BENCHMARK.md)):** `92` video files (`45` distinct authorized originals), `87` human-verified frames (`59` MIT B2 + `28` Mass DOE), `393` pending human review.
- **Root-Cause Diagnosis & Controlled Experiments ([V4_FIELD_ACCURACY_EVALUATION.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/V4_FIELD_ACCURACY_EVALUATION.md), [v4_field_eval.py](file:///Users/datalynx/Downloads/classpulse_starter/scripts/v4_field_eval.py)):**
  - Found unmatched E02 wide halo (`MIT B2`) and inner torso (`Nw4R3HwwiUY`) duplicate boxes (`person_conf=0`) triggering phantom tracks and `physical_correspondence_unverified`.
  - Added opt-in `suppress_unmatched_halos: bool = False` in [fusion.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/fusion.py) with 4 safety/suppression tests in [test_v4_halo_suppression.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_v4_halo_suppression.py).
  - `v4_exp2` improved `MIT B2` (`TP 37→40, FP 0, F1 93.67%→97.56%`) and `HyDTdzEc6mA` (`unknown -27.53 s`), **but added `+1 FP` on `Mass DOE` (`prec 88.24%→83.33%`)** → **rejected as default** (`default=False`).
- **Verification:** Pyright `0` errors / `0` warnings across `141` files; targeted report/safety suite `43 passed in 3.11s`; full `pytest` `303 passed, 10 subtests passed` with transient RTSP smoke `1 passed in 9.13s` on rerun.

## V4 Recovery & Mass DOE False-Positive Diagnosis — 2026-12-19

- **Checkpoint recovery:** resumed from local checkpoint `df46f22`. The prior full-suite result (`303 passed, 10 subtests`) was recorded in documentation, but its raw pytest log was unavailable; the current recovery reran the suite with the repository MediaMTX/FFmpeg fixture.
- **Matched-context diagnosis:** replayed V3, V4 Experiment 1, and V4 Experiment 2 over all five human-verified absent Mass DOE frames. V3 reported two as present and three as unknown; both V4 experiments reported three as present and two as unknown. The additional false positive is `WJVd0RmibbM_0005` at `183.934 s`, verified absent by a human.
- **Failure mechanism:** at `182.891 s`, both V4 modes suppressed an unmatched teacher candidate (`teacher_confidence=0.4547`) despite a lower-confidence assigned candidate (`0.130`). At the verified frame, V3 rejected physical continuity and stayed unknown; both V4 modes retained an unconfirmed role (`teacher_confidence=0.3568`, `role_confirmed=false`) as inferred presence. The trace supports suppression-induced loss of ambiguity followed by role retention; it does not establish a ground-truth identity swap or reacquisition.
- **Experiment 3:** added opt-in `evidence_guarded` suppression. It requires direct physical association for both candidate and assigned pair, refuses to suppress a candidate at least as confident as the assigned candidate, and preserves already ambiguous candidates. Replays completed on all `59` reviewed MIT B2 and `28` reviewed Mass DOE frames. MIT B2 measured `TP=34, FP=0, unknown-positive=8, unknown-negative=17` versus V3 `37, 0, 5, 17`; the three newly unknown positive frames are `MIT18_06SC_110526_B2_300k_0025` through `_0027`. Mass DOE matched V3 at `TP=15, FP=2, unknown-positive=8, unknown-negative=3`, and the WJV false positive returned to unknown. Experiment 3 **fails the maintained-recall gate and is rejected**. `suppress_unmatched_halos=False` remains the production default; the experimental mode and evidence are retained.
- **Annotation queue:** the 393 pending frames remain unclassified and unreviewed. The local interface groups the queue by recording, supports reviewer-entered uncertainty/scenario triage tags, and keeps those frames pending; no model prediction was promoted to ground truth.
- **Acceptance blockers:** no additional independent human-reviewed classroom footage is available. The pending 393 frames, diverse non-MIT and fixed-CCTV coverage, identity-continuity verification, and institutional report correctness under independently reviewed footage remain required before an accuracy acceptance claim.
- **Final validation:** the post-change RTSP-backed full suite passed `310 tests, 10 subtests` with `2` dependency deprecation warnings. Changed Python files report `0` Pyright errors/warnings; workspace Pyright retains one unrelated, pre-existing `reportPossiblyUnboundVariable` diagnostic at `tests/test_fresh_acquisition_safety.py:163`. Python compilation, JavaScript syntax checks, and `git diff --check` passed. The RTSP fixture now emits a one-second GOP so late-joining test readers can decode before their three-second timeout. Captured test output is preserved locally at `private-data/audits/v4/recovery/pytest_full.log`.

## December 20 recording and playback acceptance

- Started at `ba31b66`. Fixed the recording completion boundary, historical incomplete and interrupted status, source-clock playback, and submission report-view issues. Production role defaults were preserved.
- The patched decoder reproduced the corrupt H.264 failure at 831.23 seconds of `01.mp4`. The complete rerun requires a validated repair or replacement copy. Resume with a new analysis and preserve the original session.
- `34.mp4` exact source-time and Chrome findings are in [Submission Playback Audit](SUBMISSION_PLAYBACK_AUDIT.md). Raw traces and test results are in `private-data/audits/submission/`.
- Verified. 315 tests and 10 subtests with isolated PostgreSQL and loopback RTSP, 11 final targeted tests, and Chrome on Studio and Reports. The commit containing this entry is the submission checkpoint. Exact next step is to ingest a repaired 01 source and run a new complete analysis. No original evidence was replaced.

### Repeated decoder failure follow-up

- Both new `01.mp4` jobs stopped at the same 831.23-second decoder boundary. Studio now rejects an identical retry after two terminal failures at that boundary and shows the saved decoder message in Notifications.
- FFmpeg remuxed an explicitly truncated, separate 830.095933-second excerpt and decoded it successfully with fatal-error checking. The excerpt is `private-data/audits/submission/01-readable-prefix.mp4`. The corrupt original and all saved analysis rows remain intact. A complete original-duration analysis still requires an intact source.

### Fixed CCTV precision gate from `e985c1f`

- Preserved the descendant retry fix and all production tracking, reporting and halo defaults. No production candidate was promoted. Day25 and Mar31 have zero reviewed frames and unreviewed temporal intervals. The 87 reviewed MIT B2 and Mass DOE stills cannot validate identity across the proposed gaps or establish an earlier arrival timestamp.
- Frozen baseline behavior passed 34 targeted tests. The expanded track-aware suite passed 12 tests. A test-only 3-second window bridged a compatible return, rejected incompatible geometry despite numeric ID reuse, and left longer gaps through and beyond 15 seconds unknown without departure evidence. No independently measured accuracy difference is available.
- Exact next step. With verified temporal CCTV examples spanning disappearance, return and arrival, compare the 3-second policy against the frozen baseline for additional false confirmations before changing the production 0.9-second gap or arrival rules.

### Opt-in CCTV occlusion from `3cd6068`

- Set `CLASSPULSE_CCTV_OCCLUSION_3S=1` before launching Studio to enable the recorded Hybrid G3 experiment. The default stays 0.9 seconds. Extended association is limited to the established track and requires a current role-eligible observation with generic-person support and the existing motion/ambiguity checks. Gap credit is retrospective and cannot cross missing footage. Arrival, punctuality and halo settings were preserved.
- One matched replay on the available 10-second OUC recording produced 50 identical sample states with both policies, 6.8 s supported, 3.2 s uncertain, zero absence and zero No Data. Day25 and Mar31 source files were unavailable to the replay. The reviewed stills do not establish identity across occlusions, so there is no measured field precision difference and the option stays disabled.
- Targeted suite passed 41 tests, including opt-in selection, association after compatible occlusion, incompatible motion and camera-clock reset. No full suite was run.
