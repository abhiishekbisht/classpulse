# Evaluation protocol

The operating-point runner accepts a JSON object with split and frames. Each frame contains teacher_boxes (pixel xyxy), teacher_predictions (box and confidence), and a boolean or null teacher_present prediction. Include reviewed empty frames. Use full low-confidence predictions before deployment NMS. Greedy class-specific matching uses IoU 0.5. Missing classifications enter unknown coverage. Balanced accuracy requires both ground-truth classes among classified frames.

Run classpulse.evaluation with --sweep on validation data for confidence/NMS sweeps. Compare teacher-only, person association and temporal confirmation on identical recording groups. Use standard detector validation for mAP. Official IDF1 and HOTA require a compatible ground-truth/tracker export and TrackEval. Timing, latency, dropped-frame and hidden-set evaluation remain pending.

## M3.2A inference optimization foundation · 8 December 2026

The default profile is `baseline` in `configs/inference_profiles.json`: image size 640, candidate floor .10, role-confirmation threshold .449, detector/fusion NMS IoU .70, tracking association IoU .35, 2 sampled FPS, and preferred device MPS. The registered checkpoint and registry settings were not changed. The lower candidate floor preserves boxes for tracking, while `Session` independently gates direct role evidence at .449. Tracking and person association remain separate. Contextual role scores remain heuristic. No competition confidence display bands or report policy changed. The other eight one-factor profiles vary candidate floor (.20/.30), image size (800/960), NMS (.50/.60), or sampling (5/10 FPS); none is claimed optimal.

One real-checkpoint smoke used three synthetic blank 640×640 images, checksum `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`, candidate floor .10, role threshold .449, and NMS .70. It returned zero boxes, which is only a loader/inference sanity check. The host/backend reported actual device **CPU** despite requesting **MPS**. PyTorch 2.15.0 reports MPS built into the package but unavailable at runtime (`torch.backends.mps.is_available() == False`). Across three calls, cold-start-included total was 1,615 ms (p50 40.4 ms, p95 1,385.6 ms), reported effective throughput 1.86 processed FPS, process peak RSS about 437 MB, and model initialization about 783 ms. Backend-reported stage totals were 1.92 ms preprocessing, 126.0 ms neural inference, and 1,487.4 ms postprocessing. The first lazy call contaminates these three-call aggregate and tail values; this is not a steady-state benchmark. No authorized video, accuracy metric, SCB5 revalidation, or MPS performance comparison was run.

`classpulse.performance.PerformanceRecorder` retains a bounded latency window plus run-wide totals, and labels synthetic, cached replay, and recorded neural measurements distinctly. It reports requested/actual device match and checkpoint digest. Timing profiles can be replayed without model inference through existing cached-detection research utilities. Use `--diagnostic-candidates` only for authorized recordings; it streams multiple teacher boxes without lecture-role selection or lecture report generation. Ultralytics `predict` applies backend NMS before `Fusion`, so these are post-backend-NMS candidates, not raw network logits.

Next experiment: after confirming MPS availability and obtaining an independently authorized recording, warm the registered model, run the default and one-factor profiles on the same content, retain the run manifest and checksum, and compare per-frame p50/p95, effective throughput, memory, sampled-frame coverage, candidate counts and manually reviewed candidate errors. Do not infer generalization or benefit from blank-frame timing.

## Cached prediction analysis

`ml.accuracy` accepts a versioned JSON object with split and frames. Each frame has `id`, `recording`, `timestamp`, `image`, `width`, `height`, `reviewed: true`, `teacher_boxes` in original-image xyxy, and `teacher_predictions` with `box` and `confidence`. A frame with no teacher boxes must also have `verified_absent: true`. `conditions` and `occluded_gt_indices` are optional manual annotations. `role_present` may be true, false or null. Empty labels never imply absence without review.

Detections are greedily matched in confidence order at IoU 0.5 after NMS. A prediction is correct for calibration if it matches an unmatched teacher box at that threshold; unmatched and duplicate predictions are incorrect. Reliability bins, Brier score and ECE describe retained predictions above the cache collection floor and are not calibrated probabilities or detection mAP. Low-confidence correct detections can be inspected from analysis at a low threshold, while high-confidence false detections are listed individually. The native-pixel small-box threshold is 32 squared pixels. Occlusion tags require explicit annotations. Per-condition results reflect annotated tags and can overlap.

The cache collector uses Ultralytics prediction output, which already applies backend NMS. Later NMS sweeps can only suppress retained boxes further and cannot recover boxes eliminated by the backend. Use separate raw-output collection or repeated model inference for scientifically complete NMS comparisons. `sweep` shortlists detector operating points on validation only; select a final system after the temporal replay and lecture metrics. Temperature scaling or isotonic regression should be fitted only with enough independent calibration recordings and evaluated on separate recordings; fitting is not implemented here.

For temporal replay add person_predictions and verifier_predictions arrays to each frame and supply duration, period, optional calibration and lecture_truth. Verifier inputs are cached outputs, not a live verifier. Five-second event matching is an initial experimental tolerance, not an official metric. Missing lecture truth produces null metrics. Session role accuracy is based on interval state at sampled timestamps; unknown is reported separately.

## M3.1B SCB5 integrity and generalization audit · 8 December 2026

The M3.1B deep read-only scan used `ml/audit_dataset.py --full` on the local prepared dataset and source ZIP. No model inference, E02 validation, training, label editing, or dataset export was performed. All 11,425 prepared images decoded; all 11,425 have matching label files, all are teacher-positive, and there are no processed orphan labels or a test split.

| Split | Source images | Prepared images | Teacher rows / unique boxes | Unknown no-teacher candidates | Verified negatives |
|---|---:|---:|---:|---:|---:|
| Train | 8,984 | 8,426 | 8,486 / 8,433 | 555 | 0 |
| Validation | 3,240 | 2,999 | 3,226 / 3,011 | 239 | 0 |
| Test | 0 | 0 | 0 / 0 | 0 | 0 |

The archive has 40,372 train and 15,327 validation annotation rows across its original eight classes. The source class map assigns `teacher` to ID 4; the prepared set maps teacher to ID 0. Prepared labels contain 53 exact duplicate train rows and 215 exact duplicate validation rows. Their boxes have IoU ≥0.95; the audit found no additional non-identical teacher-box pairs at that threshold. These validation duplicates affect the effective ground-truth count and matching, so the registered SCB5 results should be treated as provisional until annotation review and corrected-label evaluation. The recorded 96.9% mAP50 was not recomputed here.

Cross-split file SHA-256 and decoded-pixel checks found zero exact duplicates. One raw train duplicate image pair was excluded by preparation. A bounded dHash search found 255 cross-split candidate pairs at Hamming distance ≤4. Three of the seven closest candidates (distance 2) were manually compared: two showed closely matching board/presenter scenes, and another shared a room layout with differing scene content. These are **suspected** recording or room similarities; the source filenames do not verify recording identity. Inferred numeric prefixes have no train/validation overlap (80 train groups and 18 validation groups), but prefix semantics are undocumented; 3,731 source filenames are numeric-only. No reliable recording or classroom manifest exists, and adjacent-frame provenance cannot be confirmed.

The preparation report records 87 clipped teacher boxes, five quarantined image annotation cases, 265 invalid non-teacher boxes ignored, and one exact image duplicate excluded. The processed labels contain no remaining malformed rows, and no image failed decode. The source archive's strict geometry scan flags some original teacher coordinates outside the ±1e-5 bounds; part of this is within the preparation's documented clipping tolerance. Quarantined examples still need review against the source images.

The prepared training and validation sets contain no verified negative examples. The 555 and 239 raw images without teacher class annotations are unknown, not confirmed teacher-absent frames. Dataset metadata does not encode classroom type, source recording, room, age group, teacher posture, student presentations, teacher absence, occlusion, camera angle, distance, or lighting. The current box set therefore cannot establish performance for the intended college-monitoring scenarios, or downstream report/presence-ratio accuracy. A missing or empty annotation is not proof of absence.

### Data strategy

1. Reconstruct recording and room groups from verified source metadata; keep filename prefixes as unverified hints until confirmed. Review the private perceptual-candidate manifest and assign confirmed duplicates to one split.
2. Review and correct the 268 exact duplicate prepared teacher rows (53 train, 215 validation) and the quarantined/clipped source examples. Preserve a change log and do not overwrite the current prepared set.
3. Collect authorized, exhaustively reviewed college-domain frames, including explicit teacher-absent classrooms and student presentations. Store room/recording IDs and manual conditions separately from visual appearance.
4. Build recording- and room-disjoint train, validation, and untouched test sets. Add lecture-level entry/exit and presence ground truth before evaluating punctuality and presence-ratio criteria.
5. Re-evaluate after label and split corrections. Additional training is **not justified yet** by current evidence; if the corrected, group-held-out study shows a measurable gap, consider targeted college-domain fine-tuning using permitted training examples. Do not select a larger model on parameter count alone.

Detailed evidence and six structured findings are stored in the ignored private report `private-data/audits/M3.1B/audit.json`; plots are under `artifacts/audit/M3.1B/`. These results complete the audit milestone but do not mean SCB5 passed a generalization or data-quality gate.
# M3.2B association validation

Functional checks use synthetic `Prediction` fixtures with explicit source, class, timestamp, frame, coordinate, confidence, and optional track ID. Tests verify one-to-one matching, independent teacher candidates, ambiguous/unmatched cases, stale and coordinate mismatch handling, failure/missing/empty states, deterministic assignment, and that generic person detections cannot establish teacher role. No new role policy was added.

The synthetic CPU microbenchmark used 5 warm-up and 30 measured frames, each with two teacher boxes and ten person boxes. It processed 60 teacher and 300 person candidates, associated 60, left 240 unmatched, and measured 2.313 ms total (p50 0.074 ms, p95 0.082 ms), with 1.761 ms total association work. Peak process RSS was about 20.6 MiB. This is association-only fixture timing: no neural inference, accuracy, or real-video throughput was measured. No real dual-model smoke was run because generic checkpoint AGPL-3.0 use permission is unresolved.

## M3.2C temporal tracking checks

Existing synthetic adversarial tests exercise continuous tracks, missed detections, occlusion, teacher/student crossings, competing teacher candidates, fragmented IDs, recycled IDs, false teacher evidence, another entrant after a departure, motion-supported genuine return, camera interruption, irregular timestamping and session reset. Assertions check conservative role/event handling and lineage individually; no aggregate ID-switch or fragmentation score is claimed because the fixtures are scenario assertions rather than a labeled tracking benchmark. Eight new tests add 2/5/10-FPS source-time reacquisition, elapsed-time expiry, interruption boundaries, bounded history/capacity and config validation. The full CPU unittest suite reports 122/122 passed, 0 skipped.

Tracker-only timing used `TrackManager` on a 20-detection synthetic stationary sequence, 5 warm-up updates and 30 measured updates at 2/5/10 Hz. p50/p95 update latency: 5.788/6.274 ms, 5.078/5.875 ms and 5.019/5.143 ms respectively. Cumulative time: 169.715/158.535/150.921 ms; 20 tracks and 35 observations/track; traced Python peak allocation: 192.1/133.7/132.9 KiB. These short runs are environment-sensitive and omit detector inference, frame decode and report processing. They do not establish CCTV throughput or real-world tracking quality.

BoxMOT is not installed in `.venv`; the optional adapter was not exercised with a real backend. No dependencies, models, recordings or private footage were added or used. Remaining gates are actual ByteTrack integration if desired, authorized independent college tracking/event labels, device-specific runtime verification, and a larger group-disjoint identity benchmark. Anonymous tracks do not establish personal identity.

## M3.3A temporal teacher-role evidence · 8 December 2026

This is a synthetic behavior comparison of the existing baseline and opt-in `temporal_conservative` role profile, not an accuracy evaluation. The full lightweight suite ran as `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v`: **141 total, 141 passed, 0 failed, 0 skipped**. Nineteen added tests cover the role engine and cached replay comparison.

| Synthetic case | Baseline | Temporal conservative | Interpretation |
|---|---|---|---|
| Stable teacher evidence | Confirmed at 1.0 s | Confirmed at 1.0 s | No confirmation delay on this regular fixture. |
| Isolated high-confidence box | Not confirmed | Not confirmed | One observation is insufficient. |
| Persistent low-confidence contradiction | Rejected / unconfirmed | Rejected / unconfirmed | Low-confidence evidence does not earn the role. |
| Equal competing candidates | Unknown | Unknown | Neither candidate is arbitrarily selected. |
| Persistent high-confidence student-like fixture | Selected at 1.0 s | Selected at 1.0 s | Identical observations cannot distinguish teacher from student. |
| Old same-track evidence followed by a gap | Reuses stale history immediately | Waits for fresh evidence bins | Temporal freshness reduces stale reuse at the cost of reconfirmation delay. |

Cached replay on a synthetic fixture retained equivalent unknown seconds, per-frame outcomes and normalized report content. These outcomes validate expected code paths only; no real classroom/college accuracy, lecture event or report accuracy, licensed generic-model inference, or MPS performance is established. The baseline remains the default. MPS runtime availability and authorized independent college-domain evaluation remain pending; generic model permission and SCB5 reuse permission remain unresolved/pending. Registered E02 remains selected and its checkpoint was not modified. Historical provenance remains uncertain.

## M3.3B spatial and classroom-context checks · 8 December 2026

The same 15 synthetic candidate/geometry scenarios were run against baseline, temporal-conservative, and temporal-spatial role configurations. Each profile confirmed the stable board fixture at 1.0 seconds, and each kept tied candidates unknown. Each also selected a high-confidence student at the board, a student at the doorway, and the identical teacher/student spatial behavior fixture (3/3 role-confusable cases per profile). Spatial evidence therefore produced no demonstrated teacher/student separation. For a gap beyond the temporal freshness bound, baseline could reuse the existing track history on reacquisition; temporal-only and temporal-spatial required fresh evidence bins. Synthetic mirrored polygons and equivalent 100/200-pixel box fixtures preserved normalized region membership. Missing calibration and stale/wrong-camera identity disable spatial evidence; temporal-only behavior remains available.

The cached prediction replay comparison was extended to include `temporal_spatial`. On the existing synthetic replay fixture, it retained the baseline and temporal profile's unknown seconds, per-frame outcomes, and normalized reports. These are fixture-level consistency checks, not estimates of detection accuracy, true arrival/departure accuracy, presence-ratio accuracy, or field performance.

Doorway checks use a source-time finite-line crossing and dwell, and the optional configured doorway polygon gates the intersection. A session fixture reported the first observed post-crossing sample at source time 1 s and confirmed the event at 2 s. Approach, line proximity, a path beyond the finite segment, an untrusted crossing, disappearance, and a source gap generated no event. Existing report/event integration and fragment/return regressions passed in the full suite. No timestamps were interpolated or inferred from disappearance.

A CPU-only spatial observer microbenchmark ran 600 calls for one candidate using a fully configured synthetic room: mean 0.1225 ms, p50 0.1168 ms, p95 0.2171 ms per call. This excludes detector inference, decode, report handling and MPS/GPU. The approximate 5×5 occlusion intersection and normalized image-plane distances are diagnostics; they are not real-world geometry. Camera movement or field-of-view changes are not automatically detected and require a new calibration identity.

Full lightweight regression command `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v`: **157 total, 157 passed, 0 failed, 0 skipped**. Sixteen focused spatial tests were added. No real camera or college footage, SCB5 evaluation, training, checkpoint edit, pose model, facial recognition or audio analytics was used. Engineering and automated-verification status pass; experimental validation remains synthetic and independent college evaluation remains pending.

## M3.3C behavioral and movement diagnostics · 8 December 2026

Fifteen named synthetic behavior cases were replayed with baseline, temporal and temporal-spatial role configurations; equivalent trajectory sampling expands to 17 profile runs at 2/5/10 Hz. Confirmation counts were 14/17, 12/17 and 12/17. Every profile confirmed the student-seated, student-presenter and student-moving fixtures, and the same observationally identical teacher/student fixture; this confirms the known ambiguity rather than demonstrating role accuracy. Baseline confirmed its occlusion/fragment fixtures at 3 s; freshness-aware profiles kept those fixtures unresolved. The synthetic entrant remained unconfirmed. Temporal and temporal-spatial confirmed equivalent movement at 1.0 s across all sample rates; baseline confirmation varied with sample count (1.0/0.4/0.2 s). In all cases, enabling behavioral diagnostics left the profile's `role_decision` and confirmation time unchanged. No fourth `temporal_spatial_behavioral` profile was justified.

A Python-only extractor benchmark over 256-observation histories measured 1/8/32-track batch mean/p50/p95 of 0.343/0.339/0.346, 3.002/2.999/3.077 and 12.091/12.036/12.194 ms (mean per track 0.343/0.375/0.378 ms). For six-frame cached sessions, stationary/moving candidate feature extraction p50/p95 was 0.014/0.019 and 0.016/0.051 ms; role-update p50/p95 was 0.015/0.020 and 0.012/0.021 ms. This is instrumentation-only CPU cost, not end-to-end throughput. It used no neural model or video decode. Input histories reuse the existing 256-observation cap; summaries are latest-value diagnostics. Six focused tests cover source-time normalization, stationarity, jitter and gaps, reversals/coverage/resolution, reliability and stale tracks, non-fusion, and cached replay across all 15 cases.

Recommendation: retain movement summaries as optional explanatory diagnostics through integrated component ablation, but do not fuse them into role scoring until independent, group-disjoint reviewed footage demonstrates added discrimination without correlated-evidence double counting. The tests are synthetic software checks, not real-world behavioral or role validation. The full lightweight suite ran with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v`: **163 tests, 163 passed, 0 failed, 0 skipped**; six tests were added. One pre-existing Starlette/httpx deprecation warning was emitted. E02 remains selected with its verified checksum unchanged; historical training provenance remains uncertain. MPS runtime, generic-model permission, SCB5 reuse permission, authorized footage, independent college-domain detection accuracy, and real lecture event/report accuracy remain pending or unresolved.


## M3.4 pretrained model verification · 8 December 2026

The generic YOLO11n person checkpoint was verified by matching its complete local bytes against a fresh HTTPS fetch from the official v8.3.0 asset URL; no independently published checksum is claimed. E02 registry bytes were rehashed and unchanged. Actual LocalDetector/Fusion execution ran five warm-ups and 30 measured sequential calls on generated blank input, with both actual devices reported as MPS. Initialization was 1,338.54 ms (E02) and 84.06 ms (person); measured backend-stage mean/p50/p95 was 15.59/14.41/19.02 ms and 15.63/14.54/19.32 ms. Combined sequential wall mean/p50/p95 was 31.53/29.19/37.53 ms. Peak process RSS was 567,345,152 bytes (~541 MiB), about 524,173,312 bytes (~500 MiB) above the pre-load process high-water mark. These blank-image timings do not establish detection accuracy or video throughput. No teacher/person boxes were returned; synthetic association behavior remains covered by existing tests.

No SCB5 evaluation or checkpoint load was run. Existing association tests cover one-to-one pairing, independent confidence, ambiguity, cadence, stale data, explicit class mapping and secondary failure; seven new synthetic tests cover the isolated conditional verifier interface. E02 remains the primary. Generic YOLO11n remains a local-only optional person proposal model. YOLO11s, YOLO-World and OWL-ViT are not selected. YOLOX-Nano is a conditional future candidate only, subject to checkpoint/data rights and an authorized ablation. License terms and owner decisions are recorded in [MODEL_LICENSE_AUDIT.md](MODEL_LICENSE_AUDIT.md).


Seven new synthetic tests cover the optional conditional-verifier interface: ambiguous-only trigger, independent outputs/provenance, cadence and remaining budget, candidate caps, stale/coordinate mismatch, model failures, and soft-budget overrun. No verifier prediction can promote or reject a teacher role; absence of corroboration remains uncertainty. Full lightweight regression suite: **170 passed, 0 failed, 0 skipped**. The interface is not connected to production inference, and no separate real verifier model was run.

## M3.5 integrated component ablation · 8 December 2026

Run `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m35_ablation` to regenerate the ignored M3.5 outputs. The experiment uses existing synthetic adversarial fixtures and cached replay only. It records 21 scenario cases: the 15 named cases, equivalent sampling expanded at 2/5/10 FPS, and four missing/stale-calibration, irregular-sampling and teacher departure/return variants. Reference A is detector-only E02 at 0.449/640/NMS 0.70; Reference B is the distinct tracked production configuration at candidate threshold 0.10, role threshold 0.449, 640/NMS 0.70/2 FPS, baseline tracking and context.

Reference A produced synthetic fixture box counts TP 131, FP 24, FN 1 (132 GT boxes, 155 predicted boxes; precision 0.8452, recall 0.9924). Frame confusion was TP 120/FP 24/FN 0/TN 6 across 150 fixture frames. Because fixture predictions and boxes are synthetic, these values test metric plumbing only. A does not emit a role confirmation and role counts are N/A.

For B, scenario denominators were 17 positive and 4 negative. Results: 15 correct role confirmations, 3 false role confirmations, 0 missed, 2 unresolved positive and 1 correct non-confirmation. Temporal-conservative and temporal-spatial each had 13 correct positive, 3 false positive, 0 missed, 4 unresolved positive and 1 correct negative. Each retained the same false confirmations: seated student, student presenter and moving student. Person association with copied synthetic boxes yielded the same outcomes. Behavioral diagnostics on and off yielded the same role/event outcomes. The conditional verifier case is not computable because fixture data has no independent verifier detections; the optional adapter is not in production inference.

Per-case confirmation delays, system-reported unknown seconds, frame counts and exact role states appear in JSON and Markdown. Event false/missed arrival/departure, return attribution, role transfer, event-time error, unknown-duration error versus truth, presence-duration error and presence-ratio percentage-point error are unavailable because no independent time-weighted/event ground truth exists in these fixtures. None was imputed.

Benchmark source was Python cached CPU replay, 5 warm-ups and 30 measured whole-session replays. B mean/p50/p95 wall time was ~4.04/3.88/4.56 ms and instrumented session total ~0.086 ms; person association was ~4.20/4.15/4.56 ms wall/~0.127 ms instrumented. Behavioral diagnostics were ~4.38/4.29/4.76 ms on vs ~3.97/3.88/4.22 off; feature extraction p50/p95 ~0.0116/0.0131 ms. Peak Python cache-process RSS was ~30.8 MB. This excludes neural inference and is not end-to-end or CCTV throughput. Prior M3.4 two-model MPS blank-image smoke reported ~541 MiB RSS; 8 GB app-wide headroom has not been verified. P3 cadence may reduce generic-model call count but runtime savings and resident-memory impact have not been measured; permissions still gate its use.

Provisional RC remains selected E02 plus the tracked baseline; no accuracy-optimal configuration can be selected from these heterogeneous synthetic scenarios. Temporal profiles remain experimental, generic association optional/experimental, behavior diagnostic-only/off by default, and conditional verifier deferred. Existing privacy, timebase, unknown and report safeguards remain required. No footage, SCB5 data, model load, training, weight change or operating-point evaluation was performed for M3.5.

## M4 lecture-policy ground-truth replay · 8 December 2026

Reproduce with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m4_lecture_eval`. The runner defines ten hand-authored interval/event fixtures independently of `Lecture.snapshot`: full attendance, grace and deadline boundaries, late arrival after cutoff, never arrived with reliable absence, camera no-data, exact 75%, unknown tail, early departure/return and end-grace boundary. It feeds those observations to the existing `Lecture` and `ReportService`; it does not introduce another reporting engine or load a detector/model.

Machine-readable case definitions, outputs, per-case errors and denominators: `artifacts/research/M4/lecture_results.json`. Human-readable summary: `artifacts/research/M4/lecture_report.md`. Conditional policy/report results: 10/10 expected punctuality classifications, arrival timestamp MAE 0 s (8 arrivals), departure MAE 0 s (2 departures), return MAE 0 s (1 return), presence-duration MAE 0 s over 10 scenario cases, presence-ratio MAE 0 percentage points, 0 duplicate start reports, and 1 s arrival-report publication-delay MAE (7 reports; the later-than-deadline arrival is excluded because its report records the 15-minute cutoff decision, not an arrival notification). Two fixtures with no arrival are no-arrival/no-data cases; no arrival error is imputed for them. Unknown/no-data seconds are retained by case; their total is descriptive because scenarios overlap and not a population estimate.

This measures reporting-engine behavior conditional on correctly supplied synthetic observations (evaluation A). Existing mock-detector integration suites (evaluation B) test competing people, student presenters, occlusion, camera interruptions, fragmented tracks, doorway approaches/crossings, different-person entry and separate/consecutive sessions. Student-only synthetic fixtures have produced false teacher confirmations under tracked profiles; correct presence arithmetic cannot repair mistaken identity. Integrated cases lack independent physical trajectory labels for event-error rates. Evaluation C—real-world performance—is unmeasured: no authorized classroom footage or independent college lecture annotations were used.

The original competition statement was not available in the intended project. Tested rule readings come from `docs/REQUIREMENTS.md`; exact organizer wording and sufficient reliable absence coverage remain unverified. The source coordinate begins at scheduled start and cannot encode pre-start arrivals as negative timestamps; scheduled timetable metadata is not part of the pure policy API. Field clock alignment, observation coverage interpretation, teacher identity, external report delivery and report-field requirements need the authoritative brief and field workflow.

Regression verification for this addition: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v` — 180 run, 180 passed, 0 failed, 0 skipped (nine new M4 tests); one pre-existing Starlette/httpx TestClient deprecation warning. M4 status: engineering **PASS**, automated verification **PASS**, synthetic empirical replay **PASS** with real-world validation **PENDING**, external dependency readiness **UNRESOLVED**.

## M6 integrated performance and robustness evidence · 8 December 2026

Reproduce the new generated-workload benchmark with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m6_benchmark`. It writes `artifacts/research/M6/integrated_benchmark.json` and `integrated_benchmark.md` (ignored generated artifacts). The runner uses a one-worker loopback FastAPI instance, temporary SQLite/runtime, a generated blank MP4 and isolated CPU/MPS model worker processes. It reads and verifies the registered E02 checkpoint checksum; it does not read private footage or dataset images. Model execution is within the prior local-only smoke acknowledgment documented in `MODEL_LICENSE_AUDIT.md`; no deployment permission follows from it.

E02 was tested on zero-valued 640×640 RGB arrays, five warmups plus 30 timed calls/device. CPU initialization 370.35 ms; steady total mean/p50/p95 45.49/45.86/47.50 ms; actual CPU; peak process RSS 409,984 KiB. MPS initialization 143.01 ms; synchronized steady mean/p50/p95 15.86/16.23/18.98 ms; actual MPS; peak RSS 478,096 KiB. Checkpoint SHA-256 was `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`. These are latency and integration observations only; blank inputs returned zero detections and cannot assess accuracy.

The actual recorded-neural monitor decoded a generated 10-second 640×480/10-fps blank video, sampled 20 frames (2 fps), completed on actual MPS, returned zero teacher candidates and kept the full 10-second interval unknown/no-data. Overall total p50/p95 was 14.85/75.27 ms; p95 after excluding the first five frame samples was 15.90 ms (n=15). Peak app-process RSS was 557,776,896 bytes (~532.1 MiB), and detector model reference was released; MPS allocated bytes after teardown were 0. No student/teacher detection or real-video throughput claim follows.

Cold app process-to-healthy localhost response was 320.07 ms (one measurement); idle process RSS 55,632 KiB. Repeated API timing: health p95 3.76 ms (n=30), monitor options p95 0.72 ms (n=30), status p95 0.68 ms (n=30), report retrieval p95 1.56 ms (n=10), JSON/CSV/HTML export p95 1.40/1.05/0.99 ms (n=10 each). Ten synthetic API sessions included one 3,300-second simulation (3,300 observations) and nine shorter scripted sessions; all completed with ten unique session/lecture IDs, report IDs scoped to each session, zero duplicate report/event IDs. The long simulation ran in 0.203 seconds wall time (~16,284 generated observations/s) and its source cadence was 1 fps. It is accelerated pure synthetic workload, not video processing. Temporary DB grew by 90,112 bytes across those sessions.

### Keep accuracy evidence separate

- **Historical SCB5 model validation:** registry records precision .94759, recall .93666, mAP50 .96891, mAP50-95 .78328 across 2,999 images/3,011 instances. Not repeated in M6; no college-domain implication.
- **M3.5 synthetic role ablation:** tracked baseline 15/17 positive confirmations, 3/4 false confirmations, two unresolved positives; false cases remain seated student, student presenter and moving student. Cached prediction fixture only.
- **M4 independent synthetic lecture policy:** 10/10 start classifications; zero-second event/duration/ratio error conditional on authored intervals; zero duplicate start reports. No detector/role evaluation.
- **M6 generated video:** actual E02/MPS pipeline and empty-detection/uncertainty handling; zero candidate boxes; performance only.
- **Automated software verification:** 191 passed, 0 failed, 0 skipped; a software regression result, not accuracy.
- **Independent college-domain evaluation:** pending. No real college footage or independent ground truth was used.

Three student-related false confirmations remain a central known limitation. Results do not support personal identity, real attendance accuracy, CCTV throughput, or release-level generalization claims.

---

## Package D Metric Semantics, Negative-Evidence Guardrail & 30-Minute Release Benchmark · 9 December 2026

### 1. Selective vs All-Frame Accuracy Denominators (`F21`)
`classpulse.evaluation.evaluate()` and `ml.accuracy.analyze()` explicitly report distinct non-conflated frame metrics alongside any profile digest:
- `selective_accuracy`: `(TP + TN) / known_decisions` (conditional on non-abstained frames only; never safe as an unlabelled headline metric).
- `decision_coverage`: `known_decisions / total_frames`.
- `correct_over_all_frames`: `(TP + TN) / total_frames` (counts `unknown` / `no_data` abstentions in the full denominator).
- **Verified counterexample (`tests/test_package_d.py`):** Across 1 verified negative frame (`TN`) and 9 missed/abstained frames (`unknown`), `selective_accuracy = 1.0`, while `decision_coverage = 0.1` and `correct_over_all_frames = 0.1`.

### 2. Unvalidated Negative-Evidence Adverse Judgment Guardrail
Reports triggered under unvalidated negative-evidence rules (`Not attended`, `Ended early`, or `NO` 75% criterion summary when `field_validated=False`) include `adverse_judgment_provisional=True`, `requires_human_review=True`, and `definitive_adverse_judgment_allowed=False` across UI tables and JSON/CSV/HTML exports until confirmed by a human reviewer (`review_status="confirmed"`).

### 3. Current-Release 30-Minute Generated-Video Benchmark (`D1_release_benchmark`)
Reproduce via `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.benchmark_release --workload-seconds 1800 --cpu-seconds 120` (writes `artifacts/research/D1_release_benchmark/benchmark_summary.json` and `benchmark_report.md`; preserves historical `M6` immutable).

| Metric | Full 30m MPS Run | 2m CPU Comparison Leg |
|---|---:|---:|
| Workload (`640×480` H.264 @ `2 FPS`) | `1,800.0 s` (`3,600` frames) | `120.0 s` (`240` frames) |
| Actual backend device reported | `mps` | `cpu` |
| Source sampling rate | `2.0 Hz` | `2.0 Hz` |
| Wall-clock elapsed / recorder span | `56.122 s` (`55.964 s` inner) | `11.354 s` (`11.278 s` inner) |
| Actual wall-clock throughput | **`64.327 FPS`** (`32.155×` realtime) | **`21.281 FPS`** (`10.596×` realtime) |
| Cold initialization / first frame total | `1,106.24 ms` init / `3,073.30 ms` total | `28.12 ms` init / `122.58 ms` total |
| Warm steady-state total latency (p50 / p95) | `13.20 ms` / `13.66 ms` | `44.88 ms` / `45.99 ms` |
| Snapshot / event-to-screen publish p95 | `2.64 ms` | `2.97 ms` |
| In-memory `recent_frames` / SQLite disk index | `60` cap / `3,600` persisted (`detections.sqlite3`) | `60` cap / `240` persisted |
| Process peak RSS / delta | `551.89 MiB` (`+438.31 MiB` model init delta) | `552.33 MiB` (`+0.44 MiB`) |
| `PacedFrameIterator` `1.0x` backpressure check | `2.505 s` wall over `2.5 s` source (`queue_wait_ms=2504.81`, `0` dropped) | — |

As before, blank generated frames prove decode, E02 inference stability, bounded RSS, and disk-indexed seeking — **not** unseen classroom accuracy or institutional field generalization (`F03` open).


## Package D current-release evaluation & 30-minute benchmark · 9 December 2026

### Disambiguated frame-presence & role accuracy contract (F21)
Both `classpulse.evaluation.evaluate()` and `ml.accuracy.analyze()` emit explicit, separate metrics so abstentions cannot inflate headline accuracy:
- `selective_accuracy`: `(TP + TN) / known_decisions` (evaluated only over non-abstained frames).
- `decision_coverage`: `known_decisions / total_frames`.
- `correct_over_all_frames`: `(TP + TN) / total_frames` (full-period denominator including abstentions).
- `abstained_frames` and raw `frame_counts` (`tp`, `tn`, `fp`, `fn`, `abstained`, `total`), tagged with baseline profile SHA-256 digest.
- **Verified counterexample (`tests/test_package_d.py`):** 10 frames (`1` verified TN, `9` abstentions over missed teacher boxes) yields `selective_accuracy = 1.0`, `decision_coverage = 0.1`, `correct_over_all_frames = 0.1`.

### Current-release 30-minute workload benchmark (`ml.benchmark_release`)
Reproduce in an isolated disposable root (`artifacts/research/M6/` historical files remain untouched):
```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.benchmark_release --workload-seconds 1800 --cpu-seconds 120
```
Outputs are stored under ignored `artifacts/research/D1_release_benchmark/benchmark_summary.json` and `benchmark_report.md`:

| Metric | Full 30m MPS Workload | 2m CPU Comparison |
|---|---|---:|
| Workload duration (s) | `1800.0` (30 min) | `120.0` (2 min) |
| Actual device | `mps` (`E02`) | `cpu` (`E02`) |
| Frames processed / Disk indexed | `3,600` / `3,600` | `240` / `240` |
| In-memory `recent_frames` (bounded) | `60` | `60` |
| Source sampling rate | `2.0 FPS` | `2.0 FPS` |
| Actual wall-clock throughput | `64.327 FPS` (`32.155×` real-time) | `21.281 FPS` (`10.596×` real-time) |
| Wall-clock elapsed (s) | `56.122 s` | `11.354 s` |
| Cold first-frame latency | `3,073.3 ms` | `122.58 ms` |
| Warm p50 / p95 total latency | `13.20 / 13.66 ms` | `44.88 / 45.99 ms` |
| Publish/event-to-screen p95 | `2.64 ms` | `2.97 ms` |
| Peak process RSS | `551.89 MiB` | `552.33 MiB` |

Paced `1.0×` replay over `2.5s` source span executed in `2.505s` wall time (`queue_wait_ms: 2504.81`, `0` dropped frames). Independent college-domain classroom accuracy (`F03`), teacher/student role discrimination (`F04`), and field punctuality/ratio error remain **Pending** until authorized annotated institutional footage exists.
