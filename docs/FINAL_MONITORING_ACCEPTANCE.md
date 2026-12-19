# ClassPulse Final Monitoring Acceptance Report

**Date:** 2026-12-19
**Base Checkpoint:** `506aa85` on `main`
**Pipeline:** Hybrid G3 (`teacher_yolo11n_E02_recovered_v1`, 640px, MPS, ByteTrack + Temporal Presence Engine V3)

## 1. Execution Recovery Summary

- **HyDTdzEc6mA.mp4** reconciled V3 attribution (`task-2156`) completed cleanly with exit code `0` (`private-data/audits/v3/HyDTdzEc6mA_v3_reconciled.json`), alongside `Nw4R3HwwiUY_v3_reconciled.json`.
- No orphaned background inference or RTSP processes remained running; `uvicorn` (`127.0.0.1:8000`) remained healthy.

## 2. Reconciled Uncertainty Attribution & Acquisition Investigation

- Fixed the `6.03 s` attribution discrepancy (`1,103.09 s` raw sample sum vs `1,097.06 s` canonical unknown) in `scripts/uncertainty_attribution.py` by projecting mutually exclusive canonical `unknown` intervals from `presence_ledger["intervals"]` onto sample reasons (`reconcile_unknown_reasons`), verified by `test_reconcile_unknown_reasons_prevents_duplicate_attribution` in `tests/test_fresh_acquisition_safety.py`.
- **`Nw4R3HwwiUY.mp4` (`2,154.12 s`, 5 FPS, `10,760` samples):**
  - Canonical unknown: **`631.598 s`** (primary-reason sum: **`631.596 s`**; exact reconciliation within numerical tolerance).
  - Breakdown: `track_association_rejected` (`444.244 s`), `no_viable_teacher_candidate` (`84.084 s`), `short_occlusion_unreconciled` (`55.622 s`), `missing_candidate_observation` (`28.028 s`), `role_confirmation_expired` (`13.213 s`), `temporal_evidence_expired` (`4.204 s`), `persistent_primary_retained` (`1.401 s`), and `0.200 s` each for `competing_teacher_candidate`, `competing_candidates`, `no_current_person_or_track_lost`, `insufficient_role_evidence`.
  - **145 acquisition/switch events:** `scripts/uncertainty_attribution.py` counts **all supported `tid != prev_tid` transitions** across the 35.9-minute lesson (`unknown->present: 262`, `unknown->inferred: 85`, `unknown_episode_count: 348`, median `0.8 s`, max `21.02 s`). In the 15-event sample, `10/15` are `fresh_acquisition_after_track_loss`, `3/15` are `current_teacher_evidence`, and `2/15` are `sustained_role_candidate_switch` (`tc` `0.451–0.934`, `assoc` `0.622–0.982`), reflecting ByteTrack ID resets across camera cuts and occlusions rather than inherited role confidence.
- **`HyDTdzEc6mA.mp4` (`1,664.62 s`, 5 FPS, `7,983` samples):**
  - Canonical unknown: **`493.868 s`** (primary-reason sum: **`493.870 s`**).
  - Breakdown: `track_association_rejected` (`240.657 s`), `short_occlusion_unreconciled` (`73.240 s`), `no_viable_teacher_candidate` (`70.279 s`), `role_confirmation_expired` (`48.799 s`), `missing_candidate_observation` (`25.651 s`), `no_current_person_or_track_lost` (`23.565 s`), `temporal_evidence_expired` (`10.219 s`), `insufficient_role_evidence` (`1.251 s`), `contradictory_role_evidence` (`0.209 s`).
- **Fresh-Acquisition Safety (`tests/test_fresh_acquisition_safety.py`, 6 tests passed):** Verified negative scenarios including teacher exit with student near board, multiple standing students, occluded teacher with walking student, competing candidates, numeric ID reuse + camera interruption (`No Data`), and lecture-boundary `reset_role()`.

## 3. Matched V2 vs V3 Holdout Comparison (`HyDTdzEc6mA.mp4`, 5 FPS, MPS)

| Metric | V2 Baseline (`v3_reacquisition=False`) | V3 Fix (`v3_reacquisition=True`) | Delta |
| --- | ---: | ---: | ---: |
| Direct presence (s) | 717.59 | **858.36** | +140.77 |
| Inferred presence (s) | 261.09 | **312.40** | +51.31 |
| Supported presence (s / %) | 978.68 (58.79%) | **1,170.76 (70.33%)** | **+192.08 (+11.54 pp)** |
| Unknown (s / %) | 685.94 (41.21%) | **493.87 (29.67%)** | **-192.07 (-11.54 pp)** |
| Absent / No Data (s) | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 |
| Unknown episodes / max (s) | 202 / 31.07 | 242 / **26.48** | +40 / **-4.59** |
| Track/acquisition switches | 74 | 91 | +17 |
| Wall time (s) / Peak RSS (MB) | 260.18 / 598.6 | 255.47 / 592.6 | -4.71 / -6.0 |

## 4. Mandatory Institutional Reports & Browser E2E Verification

- **Studio → Scheduled Lecture → Reports E2E (`127.0.0.1:8000`):**
  - Executed `POST /api/monitor` on `ouc_high_v1.mp4` (`10 s`) linked to `BENCH-V3` `09:00–09:55` lecture occurrence (`d8b3f59b-b3f0-40d8-ac9c-e78b588fa5fe`), completing with `analysis_complete: true` and `report_integrity: "valid"`.
  - Persisted **Class Start Report** (`CSR-20261219-BENCH-V3-c35c`, `status: INSUFFICIENT_FOOTAGE`, `lifecycle: PROVISIONAL`, shared `policy_snapshot` and `model_provenance`) and verified `/api/exception-reports/c35c1f1c-897a-4e1f-ae67-985b377dfef6/download.{json,csv,pdf}` all returned HTTP `200` (`5,851` / `887` / `2,203` bytes). Because the `10 s` clip has no departure event, `Early End Report` was not triggered on `ouc_high_v1.mp4`.
  - Combined `09:00–09:55` Class Start + Early End acceptance fixture verified in `tests/test_scheduled_reports_e2e.py` (`1 passed in 1.47s`): `LATE_START` (`480 s` delay, `180 s` beyond grace) and `ENDED_EARLY_DID_NOT_RETURN` (`2,100 s` presence, `1,200 s` absence, `300 s` temp absence, `420 s` final early departure) with PDF/CSV/JSON exports.
  - Playwright Chrome checks across `/studio`, `/reports`, and `/admin/storage` (`1440x900` and `390x844`): `0` horizontal overflow, `0` page errors.

## 5. Live RTSP Endurance (`scripts/live_monitor_probe.py`)

- **15-Minute Single-Camera Endurance (`private-data/audits/v3/endurance-1cam-15m`):**
  - `requested_s: 900`, `measured_wall_s: 900.02 s`, `outcome: "completed"`, `sampled_peak_rss_bytes: 355,106,816` (`338.7 MB`).
  - `total_observations: 4,364`, `observation_fps: 4.843 FPS`, `inference_median_ms: 60.39 ms`, `inference_p95_ms: 74.73 ms`, `preview_drops: 0`, `actual_device: {"person": "mps", "teacher": "mps"}`, `no_data_seconds: 1.13 s`, `report_ready: true`.
- **2-Minute Controlled Two-Camera Endurance (`private-data/audits/v3/endurance-2cam-2m`):**
  - `requested_s: 120`, `measured_wall_s: 120.02 s`, `outcome: "completed"`, `sampled_peak_rss_bytes: 423,788,544` (`404.2 MB`).
  - Camera 1: `578` obs (`4.73 FPS`, `88.24 ms` median, `111.04 ms` p95, `0` drops, `report_ready: true`); Camera 2: `581` obs (`4.81 FPS`, `88.96 ms` median, `116.84 ms` p95, `0` drops, `report_ready: true`).

## 6. Final Regression Suite & Remaining Limitations

- **Pyright:** `0` errors, `0` warnings across `139` files (`8.568 s`).
- **Static Checks:** `node --check classpulse/static/js/*.js`, `python -m compileall -q classpulse tests scripts ml`, `git diff --check` all passed.
- **Full `pytest` (isolated PostgreSQL + MediaMTX/FFmpeg RTSP):** **`300 passed, 2 warnings, 10 subtests passed in 50.22s`**.
- **Remaining Limitations:** Real-world teacher-role field accuracy remains unverified without human-reviewed ground truth; host swap remains high (`~7.23 / 8.19 GiB` host-wide) on the 8 GB M2, constraining concurrent multi-camera MPS runs.

## 7. Phase V4 Field Accuracy Gate & Halo-Suppression Experiment (`2e35d5c`+)

- See [V4_FIELD_ACCURACY_EVALUATION.md](V4_FIELD_ACCURACY_EVALUATION.md) and [V4_VIDEO_BENCHMARK.md](V4_VIDEO_BENCHMARK.md).
- Audited `87` human-verified frames (`59` MIT B2 + `28` Mass DOE; `393` pending). On frozen V3 (`suppress_unmatched_halos=False`): combined `TP=52, FP=2, unk_pos=13, unk_neg=20` (**`96.30%` precision**, **`80.00%` strict recall**, `MIT B2` confirmed arrival error **`+0.200 s`**).
- Symmetric unmatched halo/torso suppression (`suppress_unmatched_halos=True`, opt-in in `classpulse/fusion.py`) eliminated `3/3` halo misses on `MIT B2` (`TP 37→40, FP 0`) and reduced `HyDTdzEc6mA` unknown `-27.53 s`, **but introduced `+1 FP` (`prec 88.24%→83.33%`) on the `28` verified Mass DOE frames**, so it was **rejected as default** (`default=False`).
- **Experiment 3 (`evidence_guarded`, opt-in):** on MIT B2, `TP=34, FP=0, unknown-positive=8, unknown-negative=17` versus V3 `37, 0, 5, 17`; on Mass DOE, `TP=15, FP=2, unknown-positive=8, unknown-negative=3`, matching V3. It fixed the WJV false-positive outcome but introduced three additional MIT B2 unknown-positive frames (`..._0025`–`..._0027`), lowering combined strict recall to `75.38%` from V3's `80.00%`. **Rejected at the maintained-recall gate; remains experimental and disabled by default.**
- **Production and acceptance:** frozen V3 remains the production configuration (`suppress_unmatched_halos=False`). The 393 pending frames remain unreviewed. Identity continuity and field accuracy on independent, diverse classroom footage and institutional report correctness remain unverified; the system is not declared production-ready.
- **Recovery validation:** post-Experiment-3 MediaMTX/FFmpeg full suite passed **310 tests, 10 subtests, 2 dependency deprecation warnings** (`42.06s`); output is preserved at `private-data/audits/v4/recovery/pytest_full.log`. Changed Python files report `0` Pyright errors/warnings. Workspace Pyright retains one unrelated pre-existing `reportPossiblyUnboundVariable` diagnostic in `tests/test_fresh_acquisition_safety.py:163`. Python compilation, JavaScript syntax checks, and `git diff --check` passed. The regression fixture now emits a one-second GOP so a late-joining client can decode inside the three-second read timeout. The previous `303 passed` result predates this recovery change.
