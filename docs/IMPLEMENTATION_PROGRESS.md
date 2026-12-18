# Implementation Progress

## Completed phases

- Phase 1. Inspected `bda2872eba90551918ce68852651906b9023a76d` and created `recovery/pre-canonical-benchmark-bda2872`. Read the official Detailed Problem and Requirements PDF and reviewed the baseline report and relevant regressions. All 35 historical Hybrid G3 CSVs exist and contain only headers. Those exports and their source artifacts are preserved.
- Phase 2. The benchmark now registers authorized collection files in place, validates them through the recording catalog, and uses Studio's recorded session factory, PostgreSQL observation store and session ledger. Recorded sessions require persisted observations before report creation. The benchmark checks the recording relationship, artifact metadata and row counts before marking reports ready.
- Phase 3. Both entry points share detector, candidate preservation, tracking, role, calibration and sampling configuration. The benchmark defaults to Hybrid G3 with an explicit 5 FPS request. The Studio adaptive preset still requests 10 FPS. The effective stride and period follow the validated source FPS. Model inference throughput, full pipeline throughput and observation FPS are reported separately.
- Phase 4. Resume keys bind the original video, both verified weight files, effective configuration, policy, application source and applicable annotation files. Reuse checks the database, report metadata and artifact hashes. Attempts are saved before inference. The runner records failures and proceeds through the remaining collection.

The starting service listened on loopback port 8000 using one Uvicorn worker. Its health endpoint reported PostgreSQL connected, E02 and MPS. It reported profile `hybrid_g`, while the checked-out recorded Studio entry point selects `hybrid_g3`. The authenticated system information endpoint was unavailable to the probe, so the running revision was unverified. The checked-out baseline uses 640 px, 0.10 candidate confidence, 0.449 role threshold, NMS 0.50, and G3 track recovery. The E02 and YOLO11n SHA-256 values are recorded in the baseline report and the smoke result.

## Pending phases

- Phases 5–24 await the next execution instruction. The full benchmark rerun and sustained live acceptance session are scheduled for Phases 22–23.

## Modified files

- Planning and checkpoint documentation: `docs/FINAL_IMPLEMENTATION_PLAN.md`, `docs/IMPLEMENTATION_PROGRESS.md`.
- Shared recorded pipeline and ledger: `classpulse/monitor.py`, `classpulse/recordings.py`, `classpulse/repositories.py`, `classpulse/session.py`, `classpulse/analysis_report.py`.
- Benchmark runner and acceptance coverage: `scripts/run_36video_benchmark.py`, `tests/test_benchmark_persistence.py`.

## Regression results

- Targeted regression group: 15 passed. After extending the changed weight check, the 3 benchmark tests passed again. Coverage includes Studio settings parity with a noninteger stride ratio, PostgreSQL persistence, recorded source metadata, empty export rejection, corrupt artifact rejection, changed model/configuration/ground truth and unreadable video handling.
- First full suite: 209 passed, 10 subtests passed, 2 failed because the RTSP fixture was absent. Full rerun with loopback MediaMTX and FFmpeg: 211 passed, 10 subtests passed, 0 failed in 15.46 seconds. Two dependency deprecation warnings were reported.
- Real MPS acceptance: `ouc_low_v10.mp4` persisted 26 observations in `classpulse_eval`, with matching CSV and JSON counts and one validated JSON/CSV/PDF report set. PostgreSQL session `e6fb0e45-e008-4c28-a306-8bc636f7cd87` is linked to recording `674a7e97cfe94d218bd170323f492b21`. Effective sampling was 4.7104 FPS from a 5 FPS request. The benchmark measured 6.15 sampled frames processed per wall second and 96.21 sampled frames per second of summed inference time. Both detectors used MPS. A second invocation reused the same session after artifact validation.
- Smoke evidence is in `private-data/external-testing/results/canonical_phases_1_4_smoke.json` and `canonical_phases_1_4_smoke.log` in the same directory. The clip has no reviewed ground truth in the evaluation, so this run establishes persistence and resume behavior.

## Git checkpoints

- Preimplementation recovery branch `recovery/pre-canonical-benchmark-bda2872` at `bda2872`.
- Phase 1 plan and baseline documentation at `4d26146`.
- The commit introducing this Phases 2–4 entry is the verified benchmark batch checkpoint.

## Unresolved defects

- Physical identity fragmentation, role transfer, stale track presence, and temporal report inconsistencies remain in the pending phases. Historical invalid reports remain preserved for Phase 19.
- The benchmark validates linked source, counts, configuration and file integrity. Authoritative temporal interval and duration validation remain pending.

## Exact next execution step

Phase 5. In `Session`, trace the unmatched generic-person conversion and the consumers of `Detection.confidence` in tracking and role selection. Separate physical-person confidence from teacher-role evidence and verify that generic detections provide track support without granting teacher eligibility. Continue from this checkpoint without rerunning the completed phase batch.
