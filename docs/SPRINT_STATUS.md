# Engineering status · 7 December 2026, 21:03 IST

The previous sprint delivered a sampled recording CLI, four interval categories, typed geometry, an IoU tracker, a role heuristic, synthetic timetable examples and a FastAPI dashboard. The previous ByteTrack bridge passed application dataclasses directly to an injected backend. Its boxmot factory has no verified input/output conversion. Timetable and independent evaluation endpoints were empty. Review state used a single mutable session in server memory.

| Component | Current evidence | Open work in priority order |
|---|---|---|
| Detector and fusion | Mock-tested local teacher/person contract, lazy load, same-class hard NMS and cadence-limited one-to-one association. Synthetic adapter used in CLI test. | Feed person-only tracks into continuity. Record disagreement in snapshots. Add separately validated YOLOv7, verifier and pose backends. Soft-NMS and calibrated WBF remain experimental work. |
| Tracking and role | IoU and temporal role path exercised with mock detections. Expired tracks removed on subsequent observations. Observation history bounded to 256 per track. | Measure ID switches, implement ByteTrack tensor conversion, role handoff safeguards and motion association. |
| Timing and attribution | Recorded PTS with FPS fallback. Three distinct observations for role selection. Directed finite-line crossing with dwell, gap reset and retrospective attribution for surviving tracks. | Handle reconnects and discontinuities explicitly. Preserve first sighting separately from the observed doorway arrival. Validate the doorway in each room. |
| Presence | Observed, unknown, absence and no-data intervals. Missing frame tail tested, lower and upper ratios supported. | Implement event replay for unordered observations and a separately reported bounded-inferred interval category. Resolve possible stale outside status after a missed return. |
| Reports | SQLite revisions, evidence/review writes, export, final and preliminary report support. App restart and repeat writes tested. | Support explicit withdrawal of a prior event, retention and review conflict handling. Prevent stale snapshot reads from causing revisions. |
| Verification | Nine simulation choices and nine CPU unit tests. Operating-point box and frame metrics plus validation-only sweeps. | Complete all 30 detection-stream scenarios, event and performance metrics and TrackEval integration. |
| Data | Existing YOLO audit checks geometry, correspondence and exact cross-split duplicates. Teacher preparation records exclusions. | Source-group manifests, near-duplicate detection and independent annotation collection. |
| Application | Eight console views, saved session list, dashboard refresh setting, report export links and scenario selection. API tested. | Schedule provider, live preview and overlays, review filters, keyboard/browser QA, local write endpoint origin hardening. |
| Sources and analytics | Recorded video implemented. Live source interface accepts observations. | Frame-folder/RTSP ingestion, bounded queues, reconnect policy and isolated optional audio adapter. |
| Registration | Local config registration and rollback by version prepared. | Exercise after training with a frozen trusted checkpoint, record actual metrics and benchmark it. |

Next implementation task: replay timestamped per-track crossing, visibility and camera-health evidence into non-overlapping intervals. Test missed returns, uncertain identity across fragmentation, out-of-order frames and loss near the 75% boundary before enabling automatic reports for live streams.

## Adversarial review update · 7 December 2026

This update supersedes the earlier open items on indefinite post-exit absence and stale snapshot report writes. The recorded CLI preserves an early departure event while treating unobserved return time as unknown. Real-session report reads use the ledger. The initial on-time report can use a sighting in a configured classroom zone as evidence of presence within grace. The doorway timestamp remains a separate field.

| Official criterion | Verified by this review | Remaining judge evidence |
|---|---|---|
| Teacher detection (20%) | Recycled IDs, ambiguous overlaps and tied role scores tested with fixtures | Hidden college footage, hard-negative false positives and ID-switch rate |
| Report accuracy/timeliness (20%) | Inclusive 5/15-minute cases, uncertain crossing, early-exit retention, corrected start, persistent review | Actual doorway timing error, report latency, revisions after identity fragmentation |
| Presence ratio (20%) | Exact 75%, unknown bounds, duration conservation, occlusion and offline tail | Timestamp replay across camera resets, independently annotated session totals |
| Robustness (15%) | Malformed clock/geometry, model integrity checks, missed-return and recording-group leakage fixtures | Live reconnects, verified group assignments and real occlusion stress tests |
| Quality and reproducibility (10%) | 39 discovered CPU tests passed; Python and dashboard script syntax checked | Concurrency stress testing, browser interaction tests and full dependency integration |
| Demonstration/viva (15%) | Simulated scenarios, API exports/review and mock recorded CLI | Actual timetable, operator walkthrough and authorized recorded demonstration |

Remaining priorities: resolve identity handoffs across fragmented tracks and extrapolated room geometry; implement ordered event replay and explicit correction/withdrawal of historical exits; then measure held-out college performance and end-to-end event latency. Trusted-local deployment is still required. The optional audit uses operator-supplied source groups and does not establish dataset independence on its own.

## Integrated monitoring update

The earlier high-severity count is four. Superseding the earlier status, the recorded CLI, dashboard worker and frame-sequence demo now share the session pipeline. Live monitoring can start and stop a managed session, select a frozen registered teacher model and list events. Timetable entries can be saved and selected as metadata. The existing Simulation overview remains a set of policy examples; use Live monitoring for the detector-to-report demo.

**Verified:** 53 CPU tests, including the previously passing 39. Scenarios cover retrospective arrival, competing teacher evidence, early departure/return, no camera data, lost worker state, stale and concurrent report reads, deadline-aware secondary scheduling and randomized interval partitions. Python and inline JavaScript syntax checked. Browser access host unavailable during verification.

**Operational limits:** one local server worker; cancellation takes effect between frames. Interrupted recordings restart as a new session. RTSP reconnection, real ByteTrack handoffs, independent event timing and real-device performance remain unverified. Managed model inference requires frozen trusted weights and a permitted MP4. The official detector and session metrics await independent annotated college footage. Scripted results only verify application behavior.

## Competition review · 8 December 2026

The complete synthetic suite has 61 passing tests. Ambiguous direct candidates now interrupt person-only inferred continuity. An earlier not-attended report is revised to needs-review when later contradictory evidence appears. Report-review isolation across two SQLite sessions is covered. Dashboard source changes during a pending request are retried, and real and scripted limitation text is distinguished. JavaScript syntax passed; interactive browser verification remains pending.

Priority assessment: **critical** — independent college footage evaluation, recording/room split provenance and finished validated model are outstanding. **High** — identity handoff/fragmentation can still attribute a different person to a role; event correction and withdrawal are incomplete; multi-process concurrent workers and interrupted-session recovery require design and stress testing. **Medium** — browser controls, permissions, exports and evidence need an actual operator walkthrough; legacy policy demonstrations and live session workflows have different data paths. **Optional** — additional verifier and pose backends, RTSP and advanced metrics. E02 final registration, calibration and real inference await training completion. See `REQUIREMENTS.md` and `SUBMISSION_CHECKLIST.md` for evidence and deliverables.

## Guided demonstration and independent review · 8 December 2026

**Critical blockers.** Independent college ground truth, recording/room split provenance and evidence of generalization are outstanding. Dataset independence has not been established.

**High priority.** Fixed cross-track return attribution, retrospective promotion of a disputed doorway event, mixed-session dashboard report reads and off-grid deadline publishing. Physical identity switches within a surviving track, genuine returns after fragmentation, general historical event withdrawal and multi-worker restart recovery remain open.

**Medium priority.** Guided replay uses the shared session and ledger. All 66 lightweight tests passed. Interactive browser rehearsal and accessibility verification are outstanding because the browser access host was unavailable. Irregular source timing needs field measurement at reporting deadlines.

**Optional enhancements.** A validated ByteTrack backend and RTSP reconnection could extend the demonstrated operating conditions.

**After training.** Freeze and checksum E02, record dependencies and rights, tune thresholds on validation recordings, then score the untouched college test set and event latency. The supplied competition weights and current evidence are mapped in REQUIREMENTS.md. The five-minute script and packaging checklist are in DEMO.md and SUBMISSION_CHECKLIST.md.

## Tracking and worker ownership · 8 December 2026

| Previous open issue | Implemented and verified | Remaining limitation |
|---|---|---|
| Identity switch on a surviving backend ID | Frame-wide competition, normalized geometry and motion checks, fresh role confirmation, and expiration of historical evidence. Synthetic crossing, reused-ID displacement, shape change, weak/stale evidence and overlap cases exercised. | Two people with indistinguishable observed motion and appearance can still exchange identities undetected. Cadence, camera perspective and detector errors affect these gates. |
| Fragmented return | Bounded, one-hop motion lineage, independent teacher-role confirmation and an observed doorway entry can append a return revision. An unrelated entrant, interrupted camera, competing fragments or unsupported reversal leaves the departure open. | Stationary handoffs, long occlusions and unseen entries remain unresolved. A motion-supported link is an inference requiring field evaluation. |
| Multi-worker recovery | The supported local deployment has one dashboard owner. Its startup lock rejects a second process using the same project runtime. Process death releases the lock. New sessions can reuse anonymous track labels while keeping distinct SQLite records. | Restart starts a new session. Distributed workers, automatic in-flight replay and multi-host storage are outside this deployment. |

All 79 lightweight tests passed. Evaluate false event attribution, recovery coverage and report revision accuracy on independently annotated college trajectories before enabling operational decisions.

## M3.1A registration update · 8 December 2026

Candidate A remains registered and selected as `teacher_yolo11n_E02_recovered_v1` in configs/models and configs/selected-model.json. Its verified digest is `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`. Reproduced standard SCB5 validation is recorded at runs/detect/artifacts/evaluation/E02_RECOVERY_A_STANDARD. The operating-point report has FP 156 and FN 191. Given the verified 3011 validation instances, TP 2820 and derived P/R/F1 are conditional calculations. MPS synthetic loader smoke test passed. Historical checkpoint identity and independent college evaluation remain open.

## M3.1A closure · 8 December 2026

**Status: COMPLETE.** No checkpoint or registry artifacts were changed in this closure.

The reported experiment collision prompted a review of the available training artifacts. Repeated epoch rows and saved resume arguments are present, but they do not prove concurrent writers or identify the incident's exact cause. A managed launcher was absent. `ml.managed_train` now provides atomic per-directory locking, owner metadata, append-only operation provenance, stale-lock refusal, finalized-directory protection and explicit in-directory checkpoint resume. Supported commands and manual lock recovery are documented in `POST_TRAINING_RUNBOOK.md`. Direct Ultralytics CLI invocation bypasses this guard and managed provenance.

**Regression result:** `.venv/bin/python -m unittest discover -s tests -v`: 89 total, 89 passed, 0 failed, 0 skipped. Ten focused tests were added; the recorded-video CLI fixture also asserts selected model/device reporting. Tests use CPU, temporary paths and synthetic fixtures. No model training or resume occurred.

Remaining: historical checkpoint identity and full training-process provenance are uncertain. Independent college-domain evaluation and annotated test data remain outstanding. This closure does not proceed to M3.1B.

## M3.1B dataset integrity and generalization audit · 8 December 2026

**Status: COMPLETE as an audit milestone; dataset generalization gate: NOT PASSED.** The read-only scan and four synthetic tests are complete. No training, resume, model inference, standard validation, operating-point evaluation, dataset edit, or checkpoint/registry change occurred.

- Prepared SCB5 contains 8,426 train and 2,999 validation images; no test split. All prepared images decode and have label files. Exact duplicate annotation rows: 53 train, 215 validation. There are zero verified negatives; 555 raw train and 239 raw validation images without a teacher annotation remain unknown.
- Exact byte/pixel duplicate checks found no cross-split duplicates. Perceptual hashing surfaced 255 candidates; manual review found suspected recording/room similarity in two pairs and a shared room layout in one. None is confirmed recording leakage because source identity is unavailable. Filename group hints are undocumented.
- No reliable recording/room grouping, independent college-domain evaluation set, or explicit negative coverage exists. SCB5 reuse permission remains pending. The six findings and ordered correction strategy are in `docs/DATA_CARD.md`, `docs/EVALUATION.md`, and the private report `private-data/audits/M3.1B/audit.json`; plots are in `artifacts/audit/M3.1B/`.
- The existing E02 registration remains selected and checksum verified. Historical checkpoint identity and complete training-process provenance remain uncertain.
- **Regression result:** `.venv/bin/python -m unittest discover -s tests -v`: 93 total, 93 passed, 0 failed, 0 skipped. Four new read-only audit tests were added. Existing registry/production loader tests also passed. A Starlette/httpx deprecation warning appeared.

Historical M3.1B follow-up actions are consolidated with the current validation blockers at the end of this document. The audit's PASS does not mean SCB5 generalizes to college classrooms.

## M3.2A inference optimization foundation · 8 December 2026

**Milestone status by dimension:** Engineering implementation **PASS**. Automated software verification **PASS** (100/100 at M3.2A closure; see retained result below). Real-world optimization validation **PENDING**. Latest runtime MPS verification **PENDING** (the recorded smoke requested MPS but the backend reported CPU).

- Existing capabilities reused: lazy production detector loading and registry checksum validation; streamed/timestamped recorded-frame sampling; bounded tracker history; normalized camera calibration; optional ByteTrack adapter; existing tracking, contextual role logic, cached-detection replay, and budget-triggered resolution downshift. Missing controls are in `configs/inference_profiles.json` and are consumed by the existing infer/Fusion/Session path.
- Default baseline: 640 px, candidate floor .10, role-confirmation .449, NMS .70, tracking association IoU .35, 2 FPS, preferred MPS. Candidate floor, role threshold and visualization bands remain distinct. Weak observations may reach tracking but cannot establish direct teacher presence under the role threshold. Diagnostic mode streams multiple post-backend-NMS teacher candidates without lecture reports.
- Nine profile entries vary one factor at a time. They are experiment candidates, not tuned settings. Backend Ultralytics NMS means the adapter does not expose raw network logits.
- Three synthetic blank-frame calls through the real registered checkpoint returned zero boxes. MPS was requested; actual device was CPU. Cold-start-included total 1,615 ms / 3 frames, p50 40.4 ms, p95 1,385.6 ms, 1.86 processed FPS, peak RSS about 437 MB, initialization about 783 ms. Backend timing totals (preprocess 1.92 ms, inference 126.0 ms, postprocess 1,487.4 ms) include a cold lazy call and are not a steady-state benchmark or accuracy measurement.
- Seven focused optimization tests added. Full command `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v`: **100 total, 100 passed, 0 failed, 0 skipped**. The existing Starlette/httpx deprecation warning remains.

The MPS/profile and authorized-recording follow-up is listed in the consolidated outstanding-validation section below. The original measurements and experimental records remain unchanged.
# M3.2B generic person association · 8 December 2026

**Milestone status by dimension:** Engineering implementation **PASS**. Synthetic association verification **PASS** (14 focused tests within 114 passing tests at M3.2B closure). Real dual-model inference **PENDING**. Generic model license compatibility **UNRESOLVED**. The recorded MPS runtime result remains CPU despite the MPS request; no authorized college recording was evaluated.

`artifacts/models/yolo11n.pt` SHA-256 matches the local manifest entry (`0ebbc80d…7644ee1`) associated with Ultralytics assets v8.3.0; publisher hash is not independently verified. Inspected metadata reports detection task, person class ID 0, library version 8.2.100, embedded AGPL-3.0. The registered E02 checkpoint and its selection were left unchanged. Historical E02 training provenance and the generic asset's publisher provenance remain uncertain.

Association uses source-pixel coordinates only when both predictions have the same frame, exact timestamp, and coordinate reference. Configurable IoU/containment, normalized center distance, relative size, and ambiguity gates feed a deterministic one-to-one maximum-weight assignment. The generic person detector cannot create a teacher candidate or change teacher confidence. Stale observations are reported and never reused. P0/P1 are teacher-only; P2 cadence is 1; P3 cadence is 5. Dual use requires explicit `--association-profile P2|P3` or `--person-config ...`, and explicit `--person-license-confirmed` until permission is established.

Supported command forms (run from project root with `.venv`):

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m classpulse.infer --video "$AUTHORIZED_VIDEO" --model-config configs/selected-model.json --approved --profile baseline
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m classpulse.infer --video "$AUTHORIZED_VIDEO" --model-config configs/selected-model.json --approved --association-profile P2 --person-license-confirmed
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m classpulse.infer --video "$AUTHORIZED_VIDEO" --model-config configs/selected-model.json --approved --association-profile P3 --person-license-confirmed
```

The last two commands are syntactically supported but must not be run until AGPL compatibility/permission and input-video authorization are confirmed. `--person-license-confirmed` records operator attestation; it is not legal advice or automatic clearance. The baseline command still requires an authorized video and the existing E02 use permission. Test command `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v`: **114 total, 114 passed, 0 failed, 0 skipped** (14 new M3.2B tests; Starlette/httpx deprecation warning only).

## M3.2C advanced tracking and temporal continuity · 8 December 2026

**Milestone status by dimension:** Engineering implementation **PASS**. Automated software verification **PASS** (122/122 at M3.2C closure; eight M3.2C tests added). Real-world tracking evaluation **PENDING**. Optional ByteTrack backend verification **PENDING** (BoxMOT is not installed; the adapter was not run against a real backend).

The concrete correction replaces a reset at 1.5 nominal sample periods with a configurable 2.5-second source-time interruption threshold. This prevents irregular/skipped samples from acting like camera restarts. Gaps outside sample coverage remain no-data/unknown. After a longer interruption, continuity resets conservatively; track recovery and role freshness use elapsed source seconds. A reacquired fragment does not inherit teacher-role confirmation. Existing guards for motion/shape discontinuity, recycled backend IDs, competing detections, crossed candidates, new entrants after departure and session-local lineage remain active.

Baseline tracking configuration is in `configs/tracking_profiles.json`; run selection is exposed as `--tracking-profile baseline|lost_4s|lost_12s|iou_030|iou_045`. Existing inference profiles supply 2/5/10 FPS. None of these alternatives has been tuned or declared optimal. Track histories are capped at 256 observations and stored tracks at 256; overflow candidates are ambiguous and excluded from role evidence. Run performance output now includes tracker-update p50/p95, cumulative time, active/lost maxima and bounded history size.

Synthetic tracker updates on 20 detections/frame after 5 warm-ups and across 30 measured frames: 2 FPS p50/p95 5.788/6.274 ms; 5 FPS 5.078/5.875 ms; 10 FPS 5.019/5.143 ms. Traced Python peak allocations were 192.1/133.7/132.9 KiB, with 20 tracks and 35 observations per track. This is Python tracker-only timing, not end-to-end throughput. BoxMOT was not installed and was not added. E02 remains selected and unchanged; generic person detection remains disabled absent permission. Independent college-domain evaluation remains open.

Exact regression command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v` — **122 tests, 122 passed, 0 failed, 0 skipped**. One existing Starlette/httpx deprecation warning only.

## Consolidated outstanding validation and external readiness

This is the current source of truth for open validation/readiness work. Milestone implementation and automated software verification statuses above are independent of these items; pending validation or optional dependencies do not change an engineering PASS.

| Item | Status | Evidence or next gate |
|---|---|---|
| MPS runtime availability | **PASS for local synthetic inference; empirical optimization PENDING** | M3.4 ran E02 and generic YOLO11n on MPS on generated blank input; both backends reported actual `mps`. This does not establish field throughput or accuracy. |
| Generic pretrained model permissions | **LOCAL AGPL USE EXERCISED; PROJECT DISTRIBUTION / NETWORK TERMS UNRESOLVED** | A private local academic smoke ran under AGPL with explicit acknowledgment. The project has no root license declaration; owner must choose AGPL-compatible distribution or obtain separate written permission before releasing or exposing a covered app over a network. |
| SCB5 dataset/checkpoint permissions | **UNRESOLVED** | No explicit dataset license grant or checkpoint-specific license was found in reviewed upstream metadata. Permission request is drafted, not sent; no further SCB5 evaluation was run. |
| SCB5 provenance and annotation cleanup | **PENDING** | Verify recording/room groups and review duplicate, clipped and quarantined annotations before a defensible group-disjoint evaluation. |
| Real ByteTrack backend verification | **PENDING** | BoxMOT is absent from `.venv`; current evidence covers the in-project IoU manager and injected adapter interface only. |
| Authorized exam-hall footage availability | **PENDING** | No valid authorized recording was provided or processed. Keep diagnostic footage use gated on authorization. |
| Independent college-domain detection accuracy | **PENDING** | Requires authorized, exhaustively reviewed, recording/room-disjoint college-domain data including verified negatives. |
| Real lecture-level event and reporting accuracy | **PENDING** | Requires independent lecture event/attendance ground truth and evaluation of arrival, departure, unknown coverage, report timing and presence ratios. |
| M3.2A real-world optimization validation | **PENDING** | Compare baseline and one-factor profiles on the same authorized independent recording, with actual device, latency, memory, coverage and reviewed errors. |
| M3.2B real dual-model inference | **SYNTHETIC MODEL SMOKE PASS; FIELD EVALUATION PENDING** | Actual E02 and generic YOLO11n ran sequentially on generated blank images at MPS. No authorized classroom video, accuracy, or person-match claim. |
| M3.2C real-world tracking evaluation | **PENDING** | Requires authorized college trajectories and independent identity/occlusion/event labels; current results are synthetic behavior checks. |
| M3.3B real-room spatial validation | **PENDING** | Requires an authorized recording and validated camera-specific calibration; synthetic layouts do not establish spatial accuracy. |
| M3.3C independent behavioral / role discrimination | **PENDING** | Synthetic fixtures show role-confusable behavior; validate movement diagnostics and any future fusion on authorized, reviewed, recording-disjoint college footage. |

## M3.3A temporal teacher-role intelligence status · 8 December 2026

| Dimension | Status | Evidence / limitation |
|---|---|---|
| Engineering implementation | **PASS** | Added opt-in `temporal_conservative` time-binned role evidence, staleness and contradiction handling, release hysteresis, ambiguity preservation, structured reasons and evidence summaries. Legacy baseline remains the default. |
| Automated software verification | **PASS** | Full lightweight suite: 141 passed, 0 failed, 0 skipped. Includes 18 focused role tests and one cached replay comparison test. |
| Experimental / real-world validation | **SYNTHETIC ONLY / PENDING** | Synthetic comparisons verified expected boundaries and baseline compatibility. No independent college-domain footage, real role accuracy, lecture-level event/report accuracy, or fresh MPS runtime check was performed. |
| External dependency readiness | **PENDING / UNRESOLVED** | MPS runtime availability pending; generic pretrained model permissions and SCB5 reuse permissions unresolved/pending; authorized exam-hall footage, real ByteTrack backend verification and independent domain labels remain outstanding. |

Temporal-mode synthetic comparison: stable teacher confirmed by both profiles at 1.0 source seconds; isolated high-confidence box not confirmed; persistent low-confidence contradictions rejected; tied candidates unresolved. Both profiles also confirmed a persistent high-confidence student-like fixture at 1.0 seconds, showing the fundamental limit when teacher and student observations are indistinguishable. Temporal mode delayed reuse of stale same-track evidence until fresh bins arrived. Cached replay retained the same unknown coverage, frame outcomes and normalized report content. These findings do not establish real-world superiority or accuracy.

Registered E02 `teacher_yolo11n_E02_recovered_v1` remains selected with the previously verified SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`. Historical checkpoint/run provenance is still uncertain. M3.3A implementation and automated-verification dimensions are complete; empirical and dependency gates remain tracked independently. At the time this entry was written, M3.3B had not started; its implementation and verification are recorded below.

## M3.3B spatial intelligence and classroom context · 8 December 2026

| Dimension | Status | Evidence / limitation |
|---|---|---|
| Engineering implementation | **PASS** | Extended existing calibration and doorway systems with versioned normalized regions, overlap and boundary checks, camera/expiry validation, bounded spatial diagnostics, and opt-in `temporal_spatial` role support. Existing baseline remains default. |
| Automated software verification | **PASS** | Complete lightweight suite: **157 passed, 0 failed, 0 skipped**. Sixteen new spatial tests; cached replay comparison now includes baseline, temporal and temporal-spatial roles. |
| Experimental / real-world validation | **SYNTHETIC ONLY / PENDING** | Fifteen synthetic scenarios compared across three profiles; a separate CPU-only geometry microbenchmark was run. No camera or college-domain footage was evaluated. |
| External dependency readiness | **PENDING / UNRESOLVED** | No new external dependency required. Authorized room-specific calibration, camera-view identity/refresh, independent college data, permissions, and MPS runtime remain pending. |

**Synthetic comparison:** all profiles confirmed stable board-position evidence at 1.0 source seconds and left tied candidates unknown. All three selected the high-confidence student-presenter, student-doorway entrant and observationally identical teacher/student cases (9 of 9 profile/case outcomes). Thus spatial context did not resolve those role ambiguities. For stale same-track evidence, baseline reused history sooner; the two time-fresh profiles required fresh bins. Cached replay preserved the fixture's existing unknown coverage, frame outcomes and normalized report content. No empirical accuracy or spatial-profile superiority is claimed.

Doorway geometry reuses the finite directional line and dwell observer. Regression fixtures verify no arrival/exit event for approach, proximity, path outside the segment, unreliable crossing, disappearance or a gap. A reliable synthetic crossing recorded source time 1 s and confirmation time 2 s. The full-suite regression that initially exposed lost post-fragment crossings was corrected and the full suite then passed. These synthetic checks do not establish camera-specific doorway accuracy.

Calibrated operation requires a valid room config. Version 2 needs `camera_id`, `calibration_id`, normalized regions, expiry as appropriate, and explicit intentional overlap declarations. Pass `--camera-id` with inference to enforce camera ownership. Invalid, expired and mismatched calibration is disabled with a reason. Uncalibrated mode continues with detector/tracking/temporal evidence without inventing spatial zones. Legacy version 1 geometry is still accepted for compatibility and is identified as `legacy-unidentified`; it cannot establish camera ownership. Camera motion or a changed field of view is not automatically detected: the operator must issue/associate a new calibration identity.

The spatial-only one-candidate CPU microbenchmark measured 600 `observe` calls: mean 0.1225 ms, p50 0.1168 ms and p95 0.2171 ms. This excludes detector/video processing and is not an end-to-end speed claim. E02 remains selected with its verified digest and unchanged weights. Historical training/checkpoint provenance remains uncertain. Real MPS availability, authorized exam-hall footage, independent college detection accuracy, real lecture event/report accuracy, SCB5 reuse permissions, generic model permissions and real ByteTrack backend verification remain open in the consolidated readiness section. M3.3C implementation and software verification are recorded in the current status section at the end of this document.

## M3.3C behavioral and movement intelligence · 8 December 2026

| Dimension | Status | Evidence / limitation |
|---|---|---|
| Engineering implementation | **PASS** | Added opt-in, diagnostic-only behavioral summaries from the tracker's existing bounded observations; default remains off and no new role profile was added. |
| Automated software verification | **PASS** | Full lightweight suite: **163 passed, 0 failed, 0 skipped** (six new focused tests). |
| Experimental / real-world validation | **SYNTHETIC ONLY / PENDING** | Fifteen named scenarios compared through baseline, temporal, and temporal-spatial profiles. No authorized real-room or college accuracy evaluation. |
| External dependency readiness | **PENDING / UNRESOLVED** | Inherits open MPS, model-permission, SCB5 reuse, ByteTrack, and authorized footage gates above. |

Movement summaries include image-diagonal-normalized net/path displacement, source-time average image velocity, movement/stationary observations, direction changes/reversals, 5×5 image-grid coverage, freshness and reliability. They are image-space descriptors, never physical speed/distance. Existing `TrackObservation` history is reused (256-observation cap); no parallel trajectory store is created. Gap-spanning path is excluded, unreliable/fragmented/stale tracks are unavailable, and jitter, truncation and occlusion reduce or suppress reliability. No repeated-pattern classifier or behavioral role evidence was added because the synthetic data did not establish discriminative benefit. Zone-transition diagnostics continue to come from the existing spatial observer when configured.

Controlled cached replay compared the three existing role profiles on 15 named cases; the equivalent-sampling case expands to 2/5/10 Hz for 17 total runs/profile. Baseline confirmed 14/17, temporal and temporal-spatial 12/17. Each profile confirmed all three single-person student fixtures (seated, presenting, moving between desks); the identical teacher/student fixture was also confirmed at 1.0 s. This remains a known false-role risk, not evidence of accuracy. Temporal and temporal-spatial left occlusion and fragmentation unresolved where baseline reused its continuity; all three resolved the synthetic competing-candidate case conservatively. The entrant fixture was not confirmed. On equivalent movement sampled at 2/5/10 Hz, temporal and temporal-spatial confirmed at 1.0 s for every rate; baseline confirmed at 1.0/0.4/0.2 s, exposing its observation-count dependence. Enabling diagnostics left each profile's role decision and confirmation timestamp unchanged in every replay. These cases do not justify behavioral fusion or a fourth profile.

Python-only feature extraction benchmark on 256-observation synthetic histories (25 measured batches; detector/video/report work excluded): 1 track batch mean/p50/p95 0.343/0.339/0.346 ms; 8 tracks 3.002/2.999/3.077 ms; 32 tracks 12.091/12.036/12.194 ms. Per-track means were 0.343/0.375/0.378 ms. A six-frame cached session observed behavior extraction p50/p95 of 0.014/0.019 ms for a stationary single candidate and 0.016/0.051 ms for a moving candidate; session role-update p50/p95 was 0.015/0.020 and 0.012/0.021 ms respectively. These tiny-session timings are noisy and not throughput claims. History remains bounded by the existing tracker cap; feature extraction retains only per-frame summaries. No GPU, neural inference or footage was involved.

Recommendation: carry the summaries as optional explanatory diagnostics into later integrated component ablation, with behavioral fusion disabled. Test against independent, reviewed, recording-disjoint data before any role-score integration. Registered E02 `teacher_yolo11n_E02_recovered_v1` remains selected with the verified SHA-256 recorded above; checkpoint unchanged. Historical training provenance remains uncertain. Independent college-domain detection accuracy and real lecture event/report accuracy remain pending.


## M3.4 pretrained model verification and license resolution · 8 December 2026

| Dimension | Status | Evidence / limitation |
|---|---|---|
| Engineering implementation | **PASS** | Reused the actual YOLO11n adapter and sequential Fusion path; added the isolated optional `ConditionalVerifier` interface for ambiguous candidates. No role-score integration or default change. |
| Automated software verification | **PASS** | Full lightweight suite: **170 passed, 0 failed, 0 skipped** (seven new tests for conditional verification; no model-load/GPU dependency in tests). |
| Experimental / real-world validation | **SYNTHETIC SMOKE ONLY / PENDING** | E02 + generic YOLO11n actual model MPS smoke on generated blank input passed; no accuracy evidence or authorized classroom footage. No separate verifier model selected or tested. |
| External dependency readiness | **PARTIAL / UNRESOLVED** | Local private AGPL execution completed under explicit acknowledgment. Project-level distribution/network-deployment license decision and SCB5 dataset/checkpoint permissions remain unresolved; request draft prepared but not sent. |

M3.4 rehashed the unchanged selected E02 checkpoint. Local generic YOLO11n bytes matched a fresh official v8.3.0 release fetch; no publisher checksum is claimed. Actual E02 and person-model class IDs were checked, both reported MPS, and five warm-ups plus 30 measured sequential blank-image calls ran. YOLO11s and SCB5 YOLOv7 were not deserialized; SCB5 evaluation was not repeated. Existing Fusion supports P2/P3 person association but not ambiguity-triggered verifier execution, so a synthetic-only opt-in interface was added; no new checkpoint or dependency was downloaded.

See `docs/MODEL_LICENSE_AUDIT.md` for local inventory, license obligations, alternative model comparison and owner decisions. `docs/SCB5_PERMISSION_REQUEST.md` is an unsent draft. Required owner decision: select AGPL-compliant source/distribution/network terms or obtain written separate Ultralytics terms before any covered release/deployment; separately obtain SCB5 data, footage, checkpoint and derivative-weight permissions. M3.4 does not make these decisions, publish the project or advance to M3.5.

## M3.5 integrated component ablation and configuration selection · 8 December 2026

| Dimension | Status | Evidence / limitation |
|---|---|---|
| Engineering implementation | **PASS** | Reused existing cached replay and scenario fixtures; pinned two distinct reference configurations, wrote reproducible result/report/chart outputs, and corrected the app monitor's actual-video configuration to load the shared CLI baseline profiles and selected project checkpoint. |
| Automated software verification | **PASS** | One focused regression test verifies app baseline/profile/checkpoint identity consistency. Full suite: **171 passed, 0 failed, 0 skipped**. |
| Experimental / real-world validation | **SYNTHETIC ABLATION COMPLETE / FIELD VALIDATION PENDING** | 21 scenario cases were compared. B: 15/17 positive confirmations, 3/4 false confirmations, 0 missed confirmations, 2 unresolved positives, 1/4 correct non-confirmations. Temporal profiles: 13/17, 3/4, 0, 4, 1. Event and time-weighted presence errors are unavailable from fixture truth. No real classroom recording was used. |
| External dependency readiness | **UNRESOLVED** | M3.4 AGPL project distribution/network terms, SCB5 dataset/checkpoint permissions, authorized footage, independent college-domain accuracy, MPS field optimization, and optional backend/model rights remain open. |

**References remain distinct.** A detector-only E02 reference uses threshold 0.449, image size 640 and NMS IoU 0.70. Its cached synthetic detections yielded TP 131 / FP 24 / FN 1 across 132 fixture ground-truth boxes; this fixture-derived count is not an independent accuracy result and has no role-selection metric. B is the current tracked baseline: candidate floor 0.10, role threshold 0.449, size 640, NMS 0.70, 2 FPS, baseline tracking/context and E02 SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`.

All per-scenario outputs and denominators are in `artifacts/research/M3.5/ablation_results.json`; summary and known cases are in `ablation_report.md`, with `role_outcomes.png`. The 5-warmup/30-measurement benchmarks replayed cached synthetic predictions on CPU. B whole-replay wall mean/p50/p95 was 4.04/3.88/4.56 ms, instrumented session processing total 0.086 ms. Synthetic person association was 4.20/4.15/4.56 ms wall, 0.127 ms instrumented session total. Behavioral diagnostic on/off wall was 4.38/4.29/4.76 vs 3.97/3.88/4.22 ms; extracted feature p50/p95 was about 0.0116/0.0131 ms. Peak process RSS was ~30.8 MB for the Python cache benchmark. These timings are not neural or CCTV performance.

The 21 cases include missing and stale calibration, irregular timestamps and teacher departure/return. Student-presenter, seated-student and moving-student fixtures were false role confirmations under every tracked profile. Two-candidate and crossing cases abstained. Identity-switch/fragmentation regression fixtures exist in the continuity suite but do not carry independent identity labels for M3.5 event-attribution scoring. Person association and behavioral diagnostics did not improve role outcomes. Temporal profiles abstained more often without removing the three false confirmations. The verifier could not be compared because fixtures had no independent secondary predictions and it is not integrated. Event attribution/timing, returns/transfers, unknown-duration error versus truth and presence duration/ratio errors are N/A for lack of independent ground truth; system-reported unknown seconds are available per case, and no ground truth was invented.

The actual-video monitor was inconsistent with CLI defaults (CPU, 0.60 thresholds, 1 FPS and private-data-only checkpoint restriction). It now loads shared baseline settings (0.10 candidate floor, 0.449 role threshold, NMS 0.70, 640 px, 2 FPS, configured preferred device, baseline tracking/role) and accepts a registered checkpoint inside the project with checksum. `ml.replay_research` requires explicit threshold/NMS CLI arguments. No production detector, checkpoint, dataset or policy changed.

**Provisional RC:** keep E02 + tracked baseline. Leave temporal profiles and generic person association opt-in/experimental; keep behavioral diagnostics off by default and diagnostic-only; defer conditional verification. Keep privacy, timestamps, unknown states and official report behavior required. The 8 GB M2 whole-app suitability is not established by cached benchmarks; prior dual-model blank MPS smoke peak was ~541 MiB process RSS. P3 cadence may reduce calls but has no measured throughput benefit and remains permission-gated. Do not select an accuracy-optimal profile until independent authorized recordings exist.

## M4 lecture intelligence, punctuality, presence and reporting verification · 8 December 2026

| Dimension | Status | Evidence and limits |
|---|---|---|
| Engineering implementation | **PASS** | Reused the existing policy, report service and persistence behavior; added reproducible evaluation fixtures. No production policy defect was retained after preserving the deadline outcome and testing retrospective correction. |
| Automated software verification | **PASS** | Nine focused M4 tests; full suite **180 passed, 0 failed, 0 skipped** (previous 171-test baseline plus nine). |
| Experimental / real-world validation | **SYNTHETIC PASS / FIELD PENDING** | Independent 10-case reporting replay: 10/10 expected statuses; event MAE 0 s for 8 arrivals, 2 departures, 1 return; duration MAE 0 s; ratio MAE 0 pp. Arrival-report publication delay MAE 1 s (7 reports); no real classroom evaluation. |
| External dependency readiness | **UNRESOLVED** | Authorized classroom footage and independent college ground truth remain unavailable; generic model/SCB5 rights, actual device/runtime availability and optional ByteTrack verification are separate unresolved gates. |

**Policy source and path note.** The original competition brief was not present. M4 preserves and tests `docs/REQUIREMENTS.md` interpretations: five-minute grace inclusive, not-attended decision at 15 minutes with reliable coverage, early departure strictly before the final five-minute window, and presence threshold at least 75%. Organizer wording and sufficient reliable negative evidence remain unverified. Project root `/Users/datalynx/Downloads/classpulse_starter` is a non-Git directory; the similarly named Codex project copy is a separate directory whose M3.5 runner differs. No mirror was edited.

**Artifacts and reproduction.** `ml/m4_lecture_eval.py`; run `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m4_lecture_eval`. Machine output and readable report: `artifacts/research/M4/lecture_results.json` and `lecture_report.md`. This measures policy/report arithmetic with correct synthetic observations. Integrated role behavior remains vulnerable to student-only false confirmations; no claim of role or real-world accuracy follows. Selected E02 `teacher_yolo11n_E02_recovered_v1` remains registered/selected at the verified digest; historical training/checkpoint provenance remains uncertain. No training, model load, dataset access, weight change or M5 work occurred.

## M5 production application completion and integration · 8 December 2026

| Dimension | Status | Evidence and limits |
|---|---|---|
| Engineering implementation | **PASS** | Closed API session retrieval defect; added health preflight, timetable/session provenance validation, report metadata, explicit CPU/MPS selection, dashboard source/device cues, and session detector cleanup. |
| Automated software verification | **PASS** | Full documented suite: **188 passed, 0 failed, 0 skipped**; eight focused integration regressions added. Dashboard inline JavaScript passed `node --check`. |
| Experimental / real-world validation | **SYNTHETIC API PASS / FIELD PENDING** | Synthetic monitor lifecycle and report path verified by API tests. Browser workflow was not run after local-origin browser permission was declined. No M5 neural/authorized classroom-video run; independent college-domain accuracy and lecture event/report accuracy remain pending. |
| External dependency readiness | **UNRESOLVED** | Generic model license/deployment decision, SCB5 reuse permissions, authorized exam-hall footage, actual detector MPS execution/resource use on field workload, and optional ByteTrack backend verification remain open. Torch 2.15.0 reports MPS built/available on this host; no M5 checkpoint inference was run. |

M5 verified authoritative path `/Users/datalynx/Downloads/classpulse_starter`; the separate Codex project directory was not changed. Source-only local Git baseline is initialized after ignore verification; no remote or push. See BUILD_LOG and POST_TRAINING_RUNBOOK for the exact command, workflow, limitations and manual browser checks. E02 remains selected and checkpoint hash-verified as `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`. Historical recovered-checkpoint/training provenance remains uncertain. The 188-test suite includes prior synthetic and historical tests; M5 itself did not repeat model, dataset, checkpoint, operating-point, or field evaluation.

The consolidated outstanding-validation list remains: actual detector MPS execution and resource behavior on authorized field workload (host MPS availability is confirmed, field execution remains pending); generic pretrained model permissions; SCB5 dataset/checkpoint reuse permissions; real ByteTrack backend verification; authorized exam-hall footage; independent college-domain detection accuracy; real lecture-level event and reporting accuracy; browser acceptance; original organizer requirements/confidence-band re-verification. Do not treat these as implementation failures or as verified capabilities.

## M6 integrated benchmarking, robustness and release verification · 8 December 2026

| Dimension | Status | Evidence and limits |
|---|---|---|
| Engineering implementation | **PASS** | Added reproducible integrated benchmark runner and three focused failure-injection regressions; no model architecture, policy, UI redesign, or role heuristic changes. |
| Automated software verification | **PASS** | Full suite: **191 passed, 0 failed, 0 skipped** (188 prior + 3 M6 tests); dashboard JavaScript syntax check passed. M3.5 and M4 reproduction runners completed. |
| Experimental / real-world validation | **SYNTHETIC PASS / FIELD PENDING** | CPU/MPS blank-input latency, generated blank-video pipeline, 55 simulated minutes and 10 synthetic sessions measured. No real college recording or accuracy evaluated. Browser acceptance **NOT RUN**. |
| External dependency readiness | **UNRESOLVED** | Generic YOLO project distribution/network license decision, SCB5 reuse rights, authorized classroom footage, original competition statement, optional real ByteTrack backend, and independent college-domain labels remain open. |

Final benchmark artifacts: ignored `artifacts/research/M6/integrated_benchmark.json` and `integrated_benchmark.md`; runner: `ml/m6_benchmark.py`. Final benchmark code commit: `c2affa2b7c2715aa1099aae708308a238da9dcf2`; E02 SHA-256 unchanged. Cold process-to-health: 320.07 ms; idle app RSS 55,632 KiB. Ten synthetic sessions completed with distinct IDs and zero duplicate report/event IDs. The 3,300-second synthetic run processed 3,300 generated observations in 0.203 s (not real-time video). E02 CPU/MPS steady p95 was 47.50/18.98 ms after five warmups; the generated 2-fps blank-video MPS path completed with zero detections, unknown coverage and p95 75.27 ms overall (15.90 ms after the first five frames). Process peak was ~532.1 MiB; no accuracy claim.

All proposed internal engineering targets passed only for these generated workloads. Historical SCB5 validation, M3.5 synthetic role ablation and M4 synthetic policy arithmetic remain separate evidence sources. The three known student-related false role confirmations remain (seated, presenting, moving). No overall accuracy percentage is formed. See `docs/EVALUATION.md`, `docs/EXPERIMENT_MATRIX.md`, `docs/SUBMISSION_CHECKLIST.md` and `docs/POST_TRAINING_RUNBOOK.md` for evidence and reproduction. The manual browser checklist remains required when authorized. M6 closes engineering and automated-verification dimensions; overall release readiness remains partial pending field, browser and external gates.

## M5.1B recording library · 8 December 2026

Engineering **PARTIAL**: metadata-only recording discovery and private quarantined uploads are implemented, with a functional picker/drop upload interface. One existing file was discovered without decoding. Institutional authorization, authorized inspection/playback including seeking, exam diagnostics and inference via catalog selection remain unavailable. HTTP recorded inference is blocked until a verified authorization path exists; direct legacy monitor callers are not an authorization boundary. Multipart spool location, request-length enforcement and concurrency need further hardening. Automated verification **PASS for implemented subset**: 194 passed, 0 failed, 0 skipped; browser verification **NOT RUN**. Experimental/real-world validation **PENDING**; external readiness **UNRESOLVED**. See BUILD_LOG for limits.

## M5.1B-R recording integration · 8 December 2026

Engineering **PARTIAL**: direct `Monitor.start` now rejects recorded sources even when the legacy approval flag is true. Multipart ingress hardening, eligible generated-video authorization and validation, playback/seek and catalog-ID monitor integration remain unfinished. Automated verification **PASS for the changed boundary only**: 195 passed, 0 failed, 0 skipped. Browser and real-world validation **NOT RUN / PENDING**; external institutional footage permissions **UNRESOLVED**. See BUILD_LOG for scope.

## M5.1B-R1 authorized validation and playback · 8 December 2026

| Dimension | Status | Evidence or dependency |
|---|---|---|
| Engineering implementation | **PASS** | Controlled blank MP4 generation, evidence-scoped local authorization, persisted first-frame validation, byte-range streaming and a native Recordings player. Recorded monitor startup remains guarded. |
| Automated software verification | **PASS** | 206 passed, 0 failed, 0 skipped, including 11 new regressions. Both dashboard scripts passed syntax checks. |
| Functional and field validation | **GENERATED HTTP WORKFLOW PASS · BROWSER AND FIELD PENDING** | A live local server returned exact generated file and seek bytes, rejected an invalid range, and denied playback of a reuploaded copy. Local-origin browser inspection was not permitted. |
| External dependency readiness | **INSTITUTIONAL PERMISSION PENDING** | Local evidence checks are implemented. A designated reviewer must verify genuine institutional permission before using college footage. |

R1 closes the validation and playback items in the preceding M5.1B-R entry. Upload ingress and concurrency hardening and neural monitor integration by recording ID remain open.

## Hybrid Model & Rule-Based Intelligence · 14 December 2026

| Dimension | Status | Evidence or dependency |
|---|---|---|
| Hybrid CV & rule architecture | **IMPLEMENTED** | Added real Ultralytics `BYTETracker` adapter (`UltralyticsByteTrackAdapter`), `PostureEstimator`, explainable non-calibrated `TeacherIntelligence.explain_candidate()`, continuous H.264 `ClassroomVideoAnnotator` + authorized `render_authorized_recording` CLI, and `ml/hybrid_experiments.py` (Experiments A–F). |
| Documentation & plan alignment | **UPDATED** | Created `docs/CLASSPULSE_2_IMPLEMENTATION_PLAN.md` and updated `docs/ARCHITECTURE.md`, `docs/ACCURACY_STRATEGY.md`, `docs/BUILD_LOG.md`, and `docs/SPRINT_STATUS.md` per faculty guidance (no retraining, MacBook M2 8 GiB, no facial recognition). |
| Automated verification | **PASS** | `tests/test_hybrid_intelligence.py` (6/6 passed) and full isolated regression suite verified after final edit. |
| Field validation on real college lectures | **INSTITUTIONAL PERMISSION & HELD-OUT LABELS PENDING** | Experiments A–F harness is ready; real college lecture evaluation awaits authorized held-out ground-truth recordings. |
| External video testing & M2 benchmarks | **PASS (OPEN DATASETS)** | `10` dev + `9` held-out clips tested on `mps/mps` (`99.15%` held-out selective accuracy, `FTC` `99 -> 2`, `18.1–32.8` FPS, `556 MB` peak RSS, `244/244` tests passing). |
| Live Chrome browser QA | **PASS (PLAYWRIGHT + CHROME + REAL VIDEO)** | Executed full `mit_a1.mp4` MPS neural E2E (`300` frames, `32.75 FPS`, `0` console/5xx errors, `real_01`–`real_06` + responsive screenshots, `245/245` tests passing). |
| Studio 3.0 Phase 1 UI | **PASS (STUDIO + /legacy)** | Minimal video-first Studio served at `/`, legacy 10-view console preserved at `/legacy`, verified at `1440×900`, `1280×800`, `390×844` (`0` overflow, `0` HTTP 5xx). |
| Studio 3.0 Phase 2B Webcam AI | **PASS (FAKE-CAMERA MPS + CHROME QA)** | `WebcamInferenceManager` + `/api/webcam/*` + Studio webcam controls verified via `tests/test_webcam_phase2b.py`, MPS benchmarks (`32.9–42.5 ms`), and Playwright + Chrome (`35` frames @ `4.96 FPS`, `mps/mps`, `0` overflow); physical hardware webcam not attached in headless QA. |
