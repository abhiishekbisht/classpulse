# ClassPulse readiness verification

## Checkpoint and implementation

Work resumed from `6f01cd0` on `main`. The existing application, PostgreSQL schema, model weights, authorized recordings, historical exports, and optional annotator were preserved. The changes in this batch affect the recorded and live inference entry points, scheduled monitoring, canonical reporting, operations, and retention. The latest full brief is in [FINAL_IMPLEMENTATION_PLAN.md](FINAL_IMPLEMENTATION_PLAN.md). The data flow and module-level findings are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Recorded teacher-role comparison

Both replays decoded the same authorized recordings using Hybrid G3 and 5 requested FPS. They reused the saved E02 and YOLO11n predictions and exercised the current tracker, role selector, and presence ledger. The comparison excluded neural inference time. No model weights were changed or retrained.

| Clip and revision | Direct presence (s) | Tracking-supported presence (s) | Combined presence (s) | Uncertain (s) | Missing footage (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Day25 baseline and candidate | 326.9266 | 20.0200 | 346.9466 | 134.2007 | 0 |
| Mar31 baseline | 253.2530 | 17.6176 | 270.8706 | 66.7333 | 0 |
| Mar31 candidate | 257.0568 | 13.8138 | 270.8706 | 66.7333 | 0 |

Day25 retained the same sequence of selected track IDs and all 2,404 observations. Mar31 retained all 1,687 observations. The baseline selected the foreground track at 1.2012 s and the subsequent track at 10.4104 s. The candidate withheld the foreground acquisition and selected the subsequent track at 4.4044 s. The first trial, which required a single competing track to survive across multiple observations, was identical to baseline. The retained change allows evidence from fragmented smaller candidates to delay an ambiguous foreground acquisition. It does not merge those track identities. Established physical continuity and raw confidence remain separate.

Independent college CCTV teacher-role accuracy remains unverified. The prior SCB5 validation metrics apply to that dataset. The prior 35-recording benchmark verifies inference, persistence, artifact reconciliation, and throughput. It does not supply independent teacher-role labels. The existing automated pseudo-label tool continues to mark its output as unreviewed. No manual annotation is required to operate or continue testing the application.

## Scheduling and reporting

- Studio uploads and the recorded benchmark now share the configured G3 default. Live monitoring uses the existing single-slot live pipeline.
- Recurring lectures materialize at their own timezone-local start. A camera-less room no longer blocks another due lecture. The scheduler changes to the next occurrence in the same tick and clears the previous role through a new live session. Active interrupted sessions resume under the same occurrence-specific job ID. Downtime is recorded as No Data. Future cancellation and substitution preserve the occurrence and capture an audit record.
- The scheduled writer now persists canonical Class Start and Early End evaluations. A provisional departure can be updated to a confirmed return without a duplicate report or a final early-departure event. Missing coverage and insufficient temporal support remain visible. Policy changes require a recently authenticated super-admin and are applied to new captures. Stored report policy snapshots are preserved.
- The 55-minute acceptance scenarios reconciled exactly. The first case produced 2,580 s of presence and 720 s of confirmed absence. The second produced 2,880 s of presence, 420 s of temporary absence, and zero seconds of final early departure.
- The JSON, CSV, and PDF paths reuse the same report evaluation. Typed report and evidence routes check authorization. Exception details may show a nearby actual image only when the linked analysis, occurrence, and file checksum match. The bounded renderer prioritizes real frames near schedule landmarks and retains recent role transitions. A missing or distant frame is left unavailable.

## Operations and security

Production uses secure session cookies and explicit camera CIDRs. The validated camera URL must contain a numeric address in the allowed networks. Existing session, CSRF, role, MFA, and recent-authentication checks remain in use. Camera query credentials are omitted from status responses. Network-level egress controls remain a deployment requirement.

Retention checks a committed observation CSV before pruning raw database samples. It keeps published JSON, CSV, PDF, evidence, benchmark artifacts, and historical records without verified exports. Maintenance writes are serialized and audited. This work did not execute a production retention operation, backup restore, or reset.

Recurring revisions use explicit effective dates within the same classroom, weekday, time window, and timezone. Configured closure dates stop automatic starts. Daily idle retention supports opt-in preview or apply mode. The institutional closure list, schedule revisions, and retention mode are operator inputs. The current hardware and architecture support one active inference slot. Concurrent camera throughput, long-term resource growth, and institutional network behavior are unverified.

## Test results

- Full suite with the local MediaMTX and FFmpeg fixture passed **277 tests and 10 subtests**. Two existing dependency deprecation warnings were reported. The isolated test process used a 1 GiB upload reserve. The production reserve remains 10 GiB by default.
- Targeted reporting, scheduled resume, policy authorization, retention, and security tests passed. Python compilation, JavaScript module parsing, and `git diff --check` passed.
- Pyright 1.1.407 reported **108 workspace-policy errors** at both `6f01cd0` and the final candidate. The diagnostic comparison found no new signatures. The existing backlog remains open.
- Chrome rendered Reports at 1440×900, 1280×800, 768×1024, and 390×844 with the Urbanist font, no page errors, no HTTP 5xx responses, and no horizontal overflow. About and Alerts were exercised where visible. The policy form was exercised with both a recent session and a simulated expiration that required the password and MFA form.
- The replay, type-check, browser, and RTSP logs are in `private-data/audits/final_readiness/`. The latest benchmark and the existing historical reports were not overwritten.

## Deployment

Follow [SETUP.md](SETUP.md) for the virtual environment, PostgreSQL, migrations, admin provisioning, loopback startup, camera allowlist, reverse proxy, and backup requirements. Use a single active application worker. Record institutional camera and timetable assignments before enabling scheduled monitoring. Validate deployment with the approved stream and the report examples above.

This is a verified local implementation checkpoint. Institutional deployment still needs approved access and egress enforcement, operational retention rules, and capacity verification on the actual camera network.

## Controlled live reconnect

A new 65.86-second wall-clock test used the existing authorized clip, Apple M2, MediaMTX, and FFmpeg on loopback. The current runtime analyzed 254 observations over 63.93 seconds of session time. Both models used MPS. Effective inference reached 4.02 FPS, with 3.86 observations per wall second across the whole test. Peak Python RSS was 567.42 MiB. The publisher was deliberately stopped and restarted. The feed reconnected after four attempts, preserved valid samples on both sides, and recorded 9.99 seconds of No Data, including one contiguous 8.22-second gap. Coverage was 84.37%. JSON, CSV, and PDF were published after validation. Data and logs are in `private-data/audits/final_readiness/live_reconnect.json`.

This complements the previously recorded 30-minute acceptance. The current batch did not repeat the 35-recording benchmark or measure simultaneous camera throughput.

## Stabilization on the Apple M2

The stabilization batch reached 0 Pyright errors and 0 warnings from 108 errors under the same configuration. The isolated live suite passed 280 tests and 10 subtests. Example C reconciled 2,460 s presence and 840 s absence with 420 s arrival delay, 120 s beyond grace, 420 s temporary absence and 0 s final early departure. A and B kept their previous totals. Chrome rendered the persisted scheduled report in the lecture timezone on all four viewport sizes. Example C's two PDF exports were generated and validated, and the Early End PDF and report card were visually inspected.

The CPU and MPS runs of the same short clip agreed on all canonical state totals and generated valid artifacts. The 15-minute live attempt stopped at 211.13 wall seconds under the host swap guard after saving 1,022 observations. A validated report published after the stop. The existing verified detection and reconnect baselines were retained.

The production code validates a configured HTTPS origin for uploads and browser WebSockets, requires recent authentication for temporary-file deletion, and refuses unisolated restore targets. The default inference cap is one. The production process, databases, historical exports, sources, and model weights were preserved.

The follow-up Chrome check used authenticated requests with the session's CSRF token. It rejected invalid stream input, connected and disconnected from a live loopback RTSP source, and verified the missing-evidence state. Dynamic browser reconnection and rendering a matched evidence frame remain open.

See the [release gates](RELEASE_ACCEPTANCE_CHECKLIST.md), [same-clip benchmarks](PERFORMANCE_BENCHMARK.md), [live capacity results](MULTI_CAMERA_CAPACITY.md), and [recovery procedures](DISASTER_RECOVERY.md). Persistent logs and isolated browser/PDF evidence are under `private-data/audits/stabilization/`.

## Track-aware temporal presence follow-up

The screenshot’s Day25 session used an older Hybrid G worker with persistent tracking support disabled. In a matched G3 replay, Day25 supported time changed from 346.947 to 364.364 seconds, and Mar31 remained at 270.871 seconds. The new logic preserves role support across compatible observations with fluctuating scores, bounds retrospective gap credit, and distinguishes direct evidence, tracking support, uncertainty and unavailable footage. The isolated Chrome replay and canonical exports passed, including the annotated MP4. The full neural 10 FPS run remained blocked by the host swap guard. See [Temporal Presence Stability](TEMPORAL_PRESENCE_STABILITY_REPORT.md) for provenance, transition examples and reproducible results.

## Temporal Presence V3, Live Endurance & Final Verification — 2026-12-19

- **Reconciled Uncertainty Attribution & V3 Holdout ([TEMPORAL_PRESENCE_V3_EVALUATION.md](TEMPORAL_PRESENCE_V3_EVALUATION.md), [FINAL_MONITORING_ACCEPTANCE.md](FINAL_MONITORING_ACCEPTANCE.md)):**
  - Reconciled canonical `unknown` attribution in `scripts/uncertainty_attribution.py` (`Nw4R3HwwiUY`: `631.598 s` canonical vs `631.596 s` primary-reason sum; `HyDTdzEc6mA`: `493.868 s` canonical vs `493.870 s` primary-reason sum).
  - Matched `HyDTdzEc6mA.mp4` 5 FPS holdout comparison: V2 baseline `978.68 s` (`58.79%`) supported / `685.94 s` unknown → V3 `1,170.76 s` (`70.33%`) supported / `493.87 s` unknown (`+192.08 s` / `+11.54 pp`).
- **Live RTSP Endurance (`scripts/live_monitor_probe.py`):**
  - 15-minute single-camera (`900.02 s`): `4,364` observations (`4.843 FPS`), `60.39 ms` median inference, `338.7 MB` peak RSS, `0` preview drops, `report_ready: true`.
  - 2-minute 2-camera (`120.02 s`): `578` + `581` observations (`4.73` / `4.81 FPS`), `404.2 MB` peak RSS, `0` drops, `report_ready: true` on both cameras.
- **Verification:** `300 passed, 10 subtests passed` (`pytest -q`, `50.22s`), `0` Pyright errors/warnings across `139` files, Chrome E2E across `1440x900` and `390x844` passed with `0` overflow and `0` page errors.

## Phase V4 Field Accuracy Evaluation & Rejection Gate — 2026-12-19

- See [V4_FIELD_ACCURACY_EVALUATION.md](V4_FIELD_ACCURACY_EVALUATION.md) and [V4_VIDEO_BENCHMARK.md](V4_VIDEO_BENCHMARK.md).
- Inventoried `92` video files (`45` distinct authorized originals) and `87` human-verified frames (`59` MIT B2 + `28` Mass DOE; `393` pending).
- **V3 default (retained):** `TP=52, FP=2` (`96.30%` precision, `80.00%` strict recall; `MIT B2` `100.0%` precision / `88.10%` recall / `+0.200 s` arrival error).
- **`v4_exp2` (`suppress_unmatched_halos=True`):** Rejected as default due to `+1 FP` regression on `Mass DOE` (`88.24% → 83.33%` precision, `0` extra TP); kept opt-in (`default=False`) with 4 unit tests in `tests/test_v4_halo_suppression.py`.
- **Verification:** `0` Pyright errors/warnings across `141` files; full `pytest` `303 passed, 10 subtests passed` (+ transient RTSP smoke test `1 passed` on rerun). Project is **not** declared production-ready until field accuracy targets and remaining annotations are completed.

## V4 Recovery and Experiment 3 Decision — 2026-12-19

- **Recovered checkpoint:** local checkpoint `df46f22`; no pytest, MediaMTX, or FFmpeg test process was left running. The prior full-suite result was documented but its raw log was unavailable, so the suite is being rerun after the recovery changes. The existing loopback Uvicorn service was left untouched.
- **Mass DOE diagnosis:** matched continuous-context traces localized the false positive to `WJVd0RmibbM_0005` at `183.934 s` (source frame `4410`, human-verified absent). At `182.891 s`, V4 suppressed a `0.4547` unmatched teacher candidate despite a `0.130` assigned candidate; V4 subsequently retained an unconfirmed role and inferred presence where V3 rejected physical continuity and returned unknown. The evidence supports suppression-induced loss of ambiguity followed by role retention, not a proven identity swap or reacquisition. Annotated side-by-side evidence and detailed traces are preserved locally.
- **Experiment 3:** the opt-in evidence-guarded mode restored the WJV result to unknown and matched V3's Mass DOE aggregate (`TP=15, FP=2, unknown-positive=8, unknown-negative=3`). However, MIT B2 fell to `TP=34, FP=0, unknown-positive=8, unknown-negative=17`, versus V3 `37, 0, 5, 17`; the three new unknown-positive frames are `..._0025`–`..._0027`. Combined reviewed-set strict recall fell from `80.00%` to `75.38%`. **Experiment 3 fails the maintained-recall gate and is not accepted.** Its implementation and evaluation evidence remain available for follow-up, but it stays disabled by default.
- **Stable configuration:** `suppress_unmatched_halos=False` remains the production default. No recording- or timestamp-specific workaround was added. Existing model weights were not retrained or changed.
- **Annotation and remaining gate:** the 393 pending frames across 45 authorized original recordings remain pending. The revised annotation queue groups by recording and supports human-entered uncertainty/scenario triage; it does not mark predictions as ground truth. Accuracy acceptance remains blocked on human review of diverse, independently selected classroom footage, including fixed CCTV, civil-dress teachers, occlusions, competing candidates, and teacher-absent scenarios, plus identity-continuity and institutional-report correctness checks.
- **Regression validation:** the post-change MediaMTX/FFmpeg full suite passed **310 tests, 10 subtests, 2 dependency deprecation warnings** (`42.06s`). Changed Python files report `0` Pyright errors/warnings; workspace Pyright reports one unrelated, pre-existing `reportPossiblyUnboundVariable` diagnostic in `tests/test_fresh_acquisition_safety.py:163`. Python compilation, JavaScript syntax checks, and `git diff --check` passed. The test log is preserved locally at `private-data/audits/v4/recovery/pytest_full.log`. The RTSP fixture uses a one-second GOP to prevent late-join decoding from exceeding its three-second read timeout.
