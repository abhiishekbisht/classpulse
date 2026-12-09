# Competition submission checklist

## Outstanding validation and external readiness

Engineering implementation across Work Packages A–D and controlled-fixture Chrome acceptance are complete (**237 passed, 0 failed, 0 skipped**). External institutional/competition clearance and unseen field validation gates remain open below. Do not describe pending capabilities as field-tested.

- [x] **MPS runtime availability:** M3.4 actual-device check ran E02 and generic YOLO11n on MPS using generated blank images; this is not field optimization/accuracy evidence.
- [ ] **Project-level Ultralytics license decision:** local private AGPL research inference was exercised with explicit acknowledgment. Before distribution or network deployment, choose an AGPL-compliant release/source-offer plan or obtain written separate Ultralytics terms; no decision or agreement was made.
- [ ] **SCB5 dataset and checkpoint rights:** obtain written permission for data, source footage, annotations, supplied YOLOv7 checkpoint, derivative weights and intended competition/distribution/network use. A draft request is at `docs/SCB5_PERMISSION_REQUEST.md`; it has not been sent.
- [ ] **SCB5 provenance and annotations:** verify recording/room grouping and review duplicate, clipped and quarantined annotations before group-disjoint evaluation.
- [ ] **Real ByteTrack backend verification:** BoxMOT is not installed; verify an authorized compatible backend if ByteTrack is required.
- [ ] **Authorized exam-hall footage:** obtain valid authorization and a suitable recording before diagnostic use; none was processed for M3.2B/C.
- [ ] **Independent college-domain detection accuracy:** evaluate with authorized, exhaustively reviewed, recording/room-disjoint data including verified teacher-absent examples.
- [ ] **Real lecture-level event and reporting accuracy:** evaluate arrival/departure events, report timing, unknown coverage and presence ratios against independent lecture ground truth.
- [ ] **Independent conditional-verifier evaluation:** the opt-in interface is synthetic-tested but is not connected to production or backed by a separate cleared verifier checkpoint.
- [x] **Browser acceptance (Packages A–C):** Completed across all 10 views (`1440×900`, `1280×800`, `390×844`) on controlled H.264 known-box fixtures ([BROWSER_ACCEPTANCE_REPORT.md](BROWSER_ACCEPTANCE_REPORT.md)); Package D UI additions verified via JS syntax checks and TestClient API integration (Chrome `DevToolsActivePort` unavailable on Dec 09 after restart).
- [x] **Package D 30-minute M2 benchmark:** Executed 1,800s (`3,600`-frame @ 2 FPS) E02 workload on `mps` (`56.122s` wall clock, `64.327` wall FPS, `551.89 MiB` peak RSS) + 120s CPU leg (`21.281` wall FPS) + `1.0x` backpressure check (`artifacts/research/D1_release_benchmark/`).
- [x] **Upload limits, disk-backed seeking & metrics clarity:** Pre-multipart streaming ingress limits, atomic storage reservations, SQLite WAL `detections.sqlite3` >100s seek index, human-review guardrail for negative evidence, selective vs all-frame denominators, locked `ml/managed_train.py`, tested `constraints-mac-arm64.txt`, and cleanup inventory ([CLEANUP_REPORT.md](CLEANUP_REPORT.md)) complete.
- [ ] Confirm organiser-specific submission format, delivery location, deadlines and rights requirements before packaging (`F13`).

## Evidence available for the demonstration

- [x] Guided route, seven scripted scenarios and timed viva script are included.
- [x] Synthetic API replay checks cover a preliminary report, a final summary, a report revision and isolated session histories.
- [x] Displayed E01 epoch 3 and E02 epoch 6 validation values checked against their respective results CSVs.
- [ ] Rehearse the five-minute script in a browser on the presentation machine, including keyboard controls, report inspection and return to the dashboard.
- [ ] Attach the independent evaluation and permitted model/data provenance before making field-performance claims.

## M3.5 component-ablation status

- [x] Existing cached replay and adversarial synthetic scenario collection compared under distinct detector-only and tracked references; all scenario denominators retained.
- [x] Human-readable, machine-readable, and chart outputs generated under ignored `artifacts/research/M3.5/`.
- [x] Application actual-video monitor now uses the same selected model and baseline inference/tracking/role profiles as the CLI; one regression test covers the shared baseline configuration.
- [ ] Independent college-domain role/detection validation. Synthetic ablation cannot establish real accuracy.
- [ ] Independently reviewed event and lecture presence truth for event attribution, timestamp, duration and ratio error evaluation.
- [ ] Authorized real-video CPU/MPS and P2/P3 cadence/resource benchmarking on the target 8 GB M2.
- [ ] Resolve Ultralytics AGPL project distribution/network terms, SCB5 dataset/checkpoint permissions, and footage authorization before their relevant uses.

Keep the provisional RC as selected E02 plus the existing tracked baseline. Do not treat unmeasured/permission-gated components as validated or selected.

## M4 lecture and reporting verification

- [x] Preserve documented policy boundaries and add inclusive grace/deadline, departure and exact 75% tests.
- [x] Verify the report correction when arrival was observed before the deadline but confirmed afterward; preserve the not-attended-at-deadline outcome for an arrival that physically occurs later.
- [x] Add independent synthetic interval/event truth and separate conditional reporting-engine metrics from integrated role-inference behavior.
- [x] Record machine-readable and human-readable outputs under `artifacts/research/M4/`.
- [ ] Locate the authoritative competition statement and confirm ambiguous absence-coverage, report-field and confidence-band requirements.
- [ ] Obtain authorized, independently annotated college lectures and measure arrival/departure/return attribution, report latency, presence duration/ratio and role errors.
- [ ] Resolve relevant model/data/footage permissions and any required optional runtime dependencies before field evaluation.

M4 synthetic evaluation command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m4_lecture_eval`. It does not load weights or process video. Its zero error results are arithmetic checks conditional on hand-authored correct observation intervals; they are not classroom accuracy claims. `teacher_yolo11n_E02_recovered_v1` remains selected with checksum `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`; checkpoint and original training data were not changed. Historical checkpoint/training provenance remains uncertain.

Automated suite: **180 passed, 0 failed, 0 skipped**; nine M4 tests were added to the prior 171-test baseline. Engineering implementation and automated verification **PASS**; experimental validation **synthetic PASS / real-world PENDING**; external dependency readiness **UNRESOLVED**.

## M5 application integration and outstanding validation

- [x] Local loopback FastAPI dashboard startup, health preflight, SQLite initialization, selected-model/checkpoint identity checks, and static-asset checks.
- [x] Synthetic API lifecycle/report regression: monitor start and completion, persisted session and final report, report retrieval/export, source-mode and timetable metadata, health, and actionable invalid/corrupt session handling.
- [x] Source-only ignore policy prepared for local Git; private datasets/recordings, credentials, weights, generated artifacts/runtime, notebooks, and authorization evidence excluded. No remote or push.
- [x] Full lightweight regression: 188 passed, 0 failed, 0 skipped; dashboard inline JavaScript syntax check passed.
- [ ] Browser acceptance checklist: open local dashboard, inspect health, select an authorized recording/model/mode, start and stop/completion, inspect source/device/coverage/events, review report and export, then start an independent scheduled session. Browser automation was not run because local-origin access permission was declined.
- [x] Host runtime query: Torch 2.15.0 reports MPS built and available; this does not verify actual checkpoint inference.
- [ ] Verify actual detector device, availability and resource use on an authorized field workload; no M5 neural inference or inference-memory measurement was performed.
- [ ] Resolve generic YOLO/Ultralytics project distribution or network-use licensing and SCB5 dataset/checkpoint/derivative permissions.
- [ ] Obtain authorized exam-hall footage and independent college-domain detection labels; evaluate real lecture event/report accuracy.
- [ ] Verify optional ByteTrack backend against its installed real implementation.

Registered E02 remains selected with SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`; historical checkpoint/training provenance remains uncertain. Synthetic API tests are not field accuracy evidence. M5 implementation and automated verification pass; experimental validation remains pending; external readiness remains unresolved.

## M6 integration and release verification

- [x] Verify authoritative repository root, M5 baseline commit ancestry, clean starting tree and ignored private/weight/runtime artifacts; no remote or push.
- [x] Reproduce M3.5 cached synthetic ablation and M4 independent synthetic policy evaluation; keep them separate from historical SCB5 validation and M6 performance.
- [x] Run one-worker loopback app benchmark with temporary database/runtime; cold process to health 320.07 ms, idle RSS 55,632 KiB.
- [x] Measure health/options/status/report/export API latency, ten consecutive synthetic session lifecycles, report/event duplication and session/lecture isolation.
- [x] Exercise 55 simulated source minutes (3,300 synthetic observations), clearly labelled accelerated workload; no real-time/CCTV claim.
- [x] Under existing local-only model smoke permission, run E02 CPU and MPS five warmups/30 measurements on generated blank 640×640 inputs; verify actual device and unchanged SHA-256.
- [x] Run generated 10-second blank MP4 through the recorded-neural application path: actual MPS, 20 samples at 2 fps, zero candidates, unknown/no-data, final report and detector release.
- [x] Add and run three M6 robustness tests for unsupported/empty video cleanup and injected SQLite failure. Existing tests cover registry/checksum/class-map, fail-closed inference, timestamps/gaps, start/stop, interrupted sessions, calibration, stale writes and event idempotency.
- [x] Full lightweight regression: 191 passed, 0 failed, 0 skipped; inline dashboard JavaScript syntax check passed.
- [ ] Browser acceptance — **NOT RUN** because the previous local-origin browser permission was declined. Use the manual checklist in POST_TRAINING_RUNBOOK when authorized; do not bypass the origin gate.
- [ ] Obtain authorized college-domain video/ground truth and evaluate detection, teacher-role and lecture event/report accuracy.
- [ ] Resolve generic YOLO/Ultralytics distribution/network use terms, SCB5 checkpoint/data rights and any production deployment license.
- [ ] Validate optional ByteTrack against the actual supported backend and target classroom hardware if it is selected.

Generated benchmark JSON/Markdown under ignored `artifacts/research/M6/`; exact reproduction command is in `ml/m6_benchmark.py`. Engineering and software verification pass; field validation remains pending and external readiness unresolved. Current E02 remains selected at the verified hash; historical training/checkpoint provenance remains uncertain. Recommended demo is local loopback, one worker, baseline configuration, explicit device and clearly labelled synthetic mode. Do not demonstrate with unauthorized footage or claim teacher identity/accuracy.


## Work Package D engineering completion · 9 December 2026

- [x] **F10 Upload ingress security & atomic storage reservations:** Enforced streaming pre-multipart actual-byte cap, concurrency limiter (`UploadCoordinator`), atomic disk reservation check, and duplicate-race rollback (`tests/test_package_d.py`).
- [x] **F12 & >100 s Disk-Backed Seek History:** Implemented SQLite WAL `DetectionStore` (`detections.sqlite3`), `/api/monitor/{id}/detections`, bounded 60-frame RAM cache, `PacedFrameIterator` backpressure, and separated source rate (`2.0 FPS`) vs wall throughput (`64.33 FPS` on `mps`, `21.28 FPS` on `cpu`) across a full 30-minute (`1,800 s`, `3,600` frames) workload (`ml.benchmark_release`).
- [x] **Negative-evidence human-review gating:** Adverse judgments from unvalidated negative-evidence/attendance rules (`Not attended`, `Ended early`, `NO` 75% summary) are flagged provisional (`requires_human_review=True`, `definitive_adverse_judgment_allowed=False`) until confirmed by a human reviewer.
- [x] **F14–F16 & F20–F21 Reproducibility, Metrics, Cleanup & Packaging:** Bound `ml/managed_train.py` command targets and hashes; published selective vs coverage vs all-frame accuracy semantics (`evaluate()`, `ml.accuracy`, `/api/evaluation`); pinned [constraints-mac-arm64.txt](file:///Users/datalynx/Downloads/classpulse_starter/constraints-mac-arm64.txt); documented safe cleanup in [CLEANUP_REPORT.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/CLEANUP_REPORT.md); full regression suite **237/237 passed**.
- [ ] **Remaining External & Field Blockers (Hold Submission):** Independent annotated college-domain evaluation (`F03`), adjudicated teacher/student role differentiation (`F04`), written institutional/SCB5/Ultralytics redistribution & classroom demo rights (`F13`), and final rehearsal on approved demonstration video.
