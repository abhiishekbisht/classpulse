# Activate the completed E02 experiment

## Managed training ownership (M3.1A)

Launch new training only through `ml.managed_train`; it atomically creates `.classpulse-training.lock` in the resolved experiment directory. Each run appends owner, operation, checkpoint, outcome and timestamps to `provenance.jsonl`. A successful child command finalizes that directory; a new run cannot reuse it. Resume is explicit and must point to an existing checkpoint inside the same experiment directory. The wrapper holds the lock while its child runs and releases it after completion or a handled failure.

Example commands below are documented for future authorized training; they were **not executed** for this closure. Confirm the dataset, model and output paths before use.

```sh
# New experiment: unique experiment ID and previously unused output directory.
.venv/bin/python -m ml.managed_train --experiment-id E03_yolo11n --directory runs/detect/E03_yolo11n -- \
  .venv/bin/yolo detect train model=artifacts/models/yolo11n.pt data=private-data/processed/scb5_teacher/data.yaml project=runs/detect name=E03_yolo11n

# Explicit resume: checkpoint must be inside the same experiment directory.
.venv/bin/python -m ml.managed_train --experiment-id E03_yolo11n --directory runs/detect/E03_yolo11n --resume --resume-checkpoint runs/detect/E03_yolo11n/weights/last.pt -- \
  .venv/bin/yolo detect train model=runs/detect/E03_yolo11n/weights/last.pt resume=True
```

The training lock is released on normal exit and handled exceptions. If a process is killed, inspect `.classpulse-training.lock/owner.json`, compare host and PID, and verify the process command line with `ps -p <PID> -o pid=,command=`. Never remove a lock because it is old, because a PID check failed on another host, or because metadata is missing. Only after an operator confirms the same-host owner is gone and no writer is active, preserve evidence by renaming the lock directory to a dated `.classpulse-training.lock.stale-<timestamp>` path; then retry. If ownership remains ambiguous, stop and ask the project owner. Do not edit `provenance.jsonl` to manufacture completion.

Direct `.venv/bin/yolo ... train` or other direct Ultralytics CLI calls bypass this project lock and provenance wrapper. All managed training must use the wrapper. Other unmanaged writers are outside its protection.

M3.1A regression command (the full lightweight suite): `.venv/bin/python -m unittest discover -s tests -v`.

Run these commands from the project root **after the training terminal reports completion and returns to its prompt**. The epoch counter alone cannot establish that final checkpoint writes have finished. Use a trusted local checkpoint. Locate possible runs and select the E02 directory by inspecting its args.yaml and training terminal output.

```sh
rg --files --hidden --no-ignore -g 'results.csv' -g '!private-data/processed/**' -g '!private-data/sources/**' -g '!.venv/**' .
read -r 'E02_RUN?Completed E02 run directory: '
.venv/bin/python -m classpulse.activate "$E02_RUN" --training-exited
```

Activation requires a final epoch-30 validation row, args.yaml, and weights/best.pt. It stages a frozen local copy, loads its class map on CPU, checks for the teacher class, archives it in private-data/models/E02.pt, records its SHA-256, run path, arguments and final-epoch metrics, then selects the registered version. Final-epoch results need not equal best-checkpoint results. If registration fails after archival, inspect the archive and configs/models/E02.json before retrying; the tool refuses to overwrite an existing archive.

Set SMOKE_VIDEO to a short approved MP4, RECORDING to an approved full lecture beginning at scheduled start, and COLLEGE_VAL to an independently annotated recording-disjoint dataset YAML. VALIDATION_PREDICTIONS must follow docs/EVALUATION.md and contain reviewed validation ground truth and predictions.

```sh
.venv/bin/python -m classpulse.infer --approved --model-config configs/selected-model.json --video "$SMOKE_VIDEO" --device cpu --duration 60
.venv/bin/yolo detect val model=private-data/models/E02.pt data=private-data/processed/scb5_teacher/data.yaml split=val conf=0.001 device=mps project=private-data/post-training name=E02-standard
.venv/bin/python -m classpulse.evaluation "$VALIDATION_PREDICTIONS" --sweep
read -r 'DEPLOY_CONF?Frozen confidence selected on validation: '
.venv/bin/yolo detect val model=private-data/models/E02.pt data="$COLLEGE_VAL" split=test conf=0.001 device=mps project=private-data/post-training name=E02-independent
.venv/bin/python -m classpulse.infer --approved --model-config configs/selected-model.json --video "$RECORDING" --device mps --confidence "$DEPLOY_CONF" --calibration configs/calibration.json --preliminary
.venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000
```

The independent YAML must have a separate test split. The calibration file must describe this room. Omit --calibration for recordings without calibrated doorway coverage. For dashboard-managed recording sessions place approved MP4s in private-data/recordings and use Live monitoring. The dashboard loads the shared registered model and baseline inference/tracking/role profiles and offers explicit CPU or MPS selection; actual device is available only after successful neural inference. Check `/api/health` before starting. For a chosen deployment threshold use the CLI above. For rollback run `.venv/bin/python -m classpulse.registry "$PREVIOUS_REGISTERED_VERSION"` with an existing version.

## Accuracy research after activation

Prepare reviewed external manifest and image directory as described in EVALUATION.md, using distinct recording/room groups for validation and test. Set `MANIFEST`, `IMAGE_ROOT`, `CACHE`, `REPORT` and `QUEUE` to new paths. Run only after training ends.

```sh
.venv/bin/python -m ml.cache_predictions "$MANIFEST" "$IMAGE_ROOT" configs/selected-model.json --pixels 640 --device cpu --approved --out "$CACHE"
.venv/bin/python -m ml.accuracy analyze "$CACHE" --out "$REPORT"
.venv/bin/python -m ml.accuracy sweep "$CACHE" --out private-data/research-sweep.json
.venv/bin/python -m ml.accuracy visual "$CACHE" --images "$IMAGE_ROOT" --out private-data/review.html
# Legacy A-F cached replay: supply explicit settings; this is not the distinct M3.5 A/B reference pair.
.venv/bin/python -m ml.replay_research "$CACHE" --variants A B C --threshold 0.10 --nms 0.70
# Reproduce the current integrated synthetic comparison and exact M3.5 references.
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m35_ablation
```

For temporal replay include the required frame arrays even if empty, and use one complete lecture cache. For hard negatives, build a separate reviewed **training** cache and run `python -m ml.accuracy mine "$TRAIN_CACHE" --out "$QUEUE"`. Review the queue against the visualization, mark accepted entries and include a reason. Run `python -m ml.accuracy release "$TRAIN_CACHE" --queue "$QUEUE" --version hard-negatives-v1 --out private-data/hard-negatives-v1.json`. This produces a reviewed manifest; export into a new training dataset only after annotation and split review.

After training, the optional provenance audit can be run as `python -m ml.recordings --original "$SOURCE_ROOT" --processed "$PROCESSED_ROOT" --catalog "$RECORDING_CATALOG" --perceptual --out private-data/lineage-v1.json`. Perceptual matching and hashing can be expensive. The catalog maps original paths relative to SOURCE_ROOT to recording, classroom, frame_index and evidence. Inferred filename groups require review. Pass `--allocate-seed 42` only after every recording and classroom group is verified.

## Validate tracking and event attribution

1. Freeze the checkpoint and operating point. Use permitted, recording-disjoint college lectures with independently annotated trajectories, teacher role, visible doorway crossings, camera gaps and explicitly unresolved identity. Include student presenters, crowded crossings, seated teachers, abrupt motion, short fragmentation and a different person entering after a teacher exits.
2. Replay at the intended sampling cadence with each camera's calibration. Preserve source timestamps, prediction frame IDs and the backend ID where available. Include observed missed detections. Repeat on validation recordings at a lower cadence to measure how much the motion gates depend on sampling.
3. Compare each reported return against the annotated individual and crossing. Count correct links, incorrect links, missed true returns and withheld decisions separately. Report identity switches, time to reconfirm, entry timestamp error, confirmation delay, duration error and changes to previously issued reports. Inspect the report's return_attribution and the event's session/track lineage. Review any credited duration during camera gaps.
4. Tune motion and role thresholds only on validation recordings. Evaluate the frozen settings on untouched rooms and break results out by crowding, occlusion and frame cadence. Report sample counts and unresolved ground truth alongside rates. A similar trajectory after occlusion alone cannot establish personal identity.

## Local dashboard ownership

Run the dashboard on the local POSIX filesystem with application lifespan enabled:

```sh
.venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --workers 1 --lifespan on
```

The deployment serves one active camera-monitoring session. Startup takes an exclusive OS lock on private-data/runtime/dashboard.lock. Keep this file in place even after a crash. The kernel releases the lock when its owner exits. All dashboard instances for this project must share the same local runtime. An interrupted worker surfaces as failed on restart. Begin a new session and retain the earlier UUID when inspecting saved reports. Anonymous track IDs are meaningful only together with their session UUID.

## M3.1A recovered model

The selected provisional version is teacher_yolo11n_E02_recovered_v1 in configs/models and configs/selected-model.json. Its verified SHA-256 is `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445b46ba30515`. The operating settings are confidence 0.449, NMS IoU 0.7, image size 640 and preferred MPS. SCB5 validation is not college-domain evaluation. Historical checkpoint identity and full process provenance remain uncertain. The reported collision triggered this M3.1A safeguard; repeated epoch rows and saved resume arguments do not establish concurrent writers or a definitive cause.

Closure regression result: `.venv/bin/python -m unittest discover -s tests -v` ran 89 tests, with 89 passed, 0 failed and 0 skipped. Ten focused tests were added. No training or resume was started. Independent college-domain evaluation remains outstanding. Direct Ultralytics CLI training bypasses the managed wrapper and lock.

## M5 local application workflow and verification

From the authoritative project root, use the existing virtual environment and one worker:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1 --lifespan on
```

Open `http://127.0.0.1:8000`; inspect `/api/health` for model/registry/checkpoint digest, baseline profile, runtime DB and static assets. Health hashes the selected checkpoint but does not load it. Select Simulation only for generated demo scenarios. For Live monitoring, use an authorized local recording and permitted registered model, select CPU or MPS explicitly, acknowledge approval only when authorized, and select the matching timetable row. Verify classroom/lecture/source mode and assigned-teacher metadata before starting. The assigned teacher is not visually identified. Start one session, monitor source time, status, raw confidence, box availability, unknown/coverage intervals, events and actual device when inference succeeds. Stop or allow completion; inspect the final report, event/confirmation/publication times, source mode and review state; export if needed. Start the next lecture as a separate session and verify its session/lecture IDs and reports remain isolated. On errors, use the visible actionable response; do not reinterpret unavailable frames as teacher absence or switch modes silently.

### Manual browser acceptance checklist

Browser automation was not performed because permission to open the local dashboard origin was declined. When browser access is available, check:

1. Open the loopback dashboard and `/api/health`; verify selected E02 identity and healthy startup.
2. Confirm Simulation and Live monitoring labels are distinct. Do not infer neural inference from a synthetic session.
3. Select a permitted recording, registered E02, explicit CPU/MPS and a matching timetable entry; verify the approval requirement.
4. Start, observe source time/status/device/coverage and raw detections, then stop or complete the source. Confirm no extrapolated box during occlusion and no success banner after detector failure.
5. Review final report fields and export; start a distinct scheduled session and confirm session histories/report IDs do not cross.
6. Exercise an invalid timetable/source and unavailable model path; verify clear errors and no simulated fallback.

### M5 results and boundaries

`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v`: 188 tests, 188 passed, 0 failed, 0 skipped. The first attempt overlapped the live single-worker dashboard lease and correctly failed the health-test app startup; after stopping the server, the exact suite passed. Inline dashboard JavaScript passed `node --check`. Single local startup-to-listening observation was about 1.2 s; an idle server snapshot after startup was 52,688 KiB RSS; SQLite report database measured 12,288 bytes. These are host-specific observations, not benchmarks. Torch 2.15.0 reports MPS built and available on this host, but M5 did not run neural inference, so actual detector device, inference throughput/memory, and inference-session resource release were not measured. Prior M3.4 actual MPS blank-image results remain historical. E02 remains selected at SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`; no weight was changed. Historical checkpoint identity/training provenance remains uncertain. Independent college-domain accuracy and real lecture event/report accuracy are pending, as are generic model licensing and SCB5 reuse permissions, authorized footage, and real ByteTrack backend verification.

## M6 integrated benchmark reproduction

Stop any existing ClassPulse server before invoking the runner because the application intentionally enforces one worker per project. From the authoritative root:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m35_ablation
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m4_lecture_eval
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.m6_benchmark
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v
```

M3.5 regenerates cached synthetic ablation outputs; M4 regenerates authored policy arithmetic results. M6 starts a cold one-worker app on loopback with temp DB/runtime, then benchmarks the integrated routes/session paths and uses generated non-person inputs for local E02 CPU/MPS and video smoke. It writes ignored `artifacts/research/M6/integrated_benchmark.json` and `integrated_benchmark.md`; source is `ml/m6_benchmark.py`. It must not use private recordings or dataset images. Existing local-only model smoke acknowledgment permits only this local synthetic use; project distribution or network-service permission is separate and unresolved.

M6 measured cold process-to-healthy response at 320.07 ms, idle app RSS 55,632 KiB. E02 on generated blank 640×640 inputs (five warmups, 30 timed): CPU actual, initialization 370.35 ms, total mean/p50/p95 45.49/45.86/47.50 ms; MPS actual, initialization 143.01 ms, synchronized total mean/p50/p95 15.86/16.23/18.98 ms. CPU and MPS process peaks: 409,984 and 478,096 KiB. Generated video actual MPS: 10 seconds, 20 frames sampled at 2 fps, zero teacher candidates and unknown/no-data throughout; overall total p50/p95 14.85/75.27 ms; after first five samples p95 15.90 ms; peak process RSS 557,776,896 bytes. Backend reference was released. These are local functional/performance observations and not accuracy or CCTV performance.

The accelerated synthetic run used 3,300 observations over 3,300 source seconds (55 simulated minutes) in 0.203 wall seconds. Ten consecutive synthetic sessions all completed, had ten unique session/lecture IDs, session-scoped reports and zero duplicate report/event IDs; temp SQLite grew by 90,112 bytes. Source fixture cadence was 1 fps; generated video cadence was 2 fps. No real-time field workload was measured. All proposed M6 engineering targets passed on these specific synthetic workloads; raw distributions and failure outcomes are in the JSON. Full suite is 191 passed, 0 failed, 0 skipped.

### Browser acceptance status: NOT RUN

M5 local-origin permission was declined. Do not bypass that decision. When browser testing is authorized, manually:

1. Load the local dashboard and `/api/health`; confirm E02 version/hash and healthy status.
2. Confirm Simulation and Live monitoring labels are distinct.
3. Run one clearly synthetic session; inspect source time, unknown/no-data, status, events and report.
4. Inspect report revision and publication metadata; export JSON, CSV and HTML.
5. Complete/stop, start a second synthetic session and confirm session/lecture/report isolation.
6. Verify responsive layout and visible errors for invalid source, missing model and timetable mismatch; confirm actual inference errors never switch to simulation.

Do not use unauthorized classroom footage. Keep the three synthetic student-role false-confirmation cases documented (seated, presenting, moving). Independent college accuracy, real event/report accuracy, generic model deployment terms, SCB5 permissions, real ByteTrack verification and original competition-brief confirmation remain release blockers.

## M5.1B-R interim recording boundary

Direct `Monitor.start` now rejects recorded sources regardless of the old approval flag. The application currently supports synthetic sessions only. Recording inspection, playback, and recorded inference remain blocked until authorization and validation are implemented. Upload ingress still requires actual-byte, concurrency, and temporary-storage hardening; avoid accepting untrusted upload clients in this interim state. Full regression: 195 passed, 0 failed, 0 skipped. Browser acceptance was not run.
