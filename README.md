# ClassPulse AI — local competition starter

A portable **partial implementation**, not a competition-ready trained model. This package contains no footage or public dataset images. No cloud services or facial recognition.

## 1. Start the local dashboard

Use the existing project environment from `/Users/datalynx/Downloads/classpulse_starter`:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1 --lifespan on
```

Open http://127.0.0.1:8000. The server binds to loopback, initializes the ignored local SQLite runtime, and takes one process lock. Do not expose it to a network. Check `/api/health` for the selected registry, baseline profile, checkpoint digest, database and web assets. Startup hashes but does not deserialize model weights; the actual device is reported after successful neural inference. If startup fails, read the terminal error and resolve the stated runtime/database/lock issue. A missing or mismatched model is shown as degraded and actual inference will fail clearly; the app will not silently substitute a simulation.

Use **Simulation** for generated scenarios. For **Live monitoring**, choose a local recording and registered model, select a schedule slot if applicable, and check the approval control only when both recording and model use are authorized. Start the session, inspect status, source mode, actual device, detector confidence, coverage, intervals and reports, then stop or allow the video to complete. Reports retain distinct session, timetable lecture, event, confirmation and UTC publication information. The selected teacher name is timetable metadata and does not verify a person's identity. The dashboard shows current observed box coordinates when available, not a live image feed; it never extrapolates boxes through occlusion.

The timetable JSON can include `lecture_id`, `classroom_id`, `room`, `teacher`, `subject`, `start`, `end`, `source`, `camera_id`, and `monitoring_mode` (`recorded_neural` or `synthetic_demo`). Missing lecture IDs are generated on save; same-classroom overlaps and duplicate IDs are rejected. Saved timetable and runtime data remain under ignored `private-data/`.

## 2. Model and dataset acquisition

See `configs/sources.json` and `docs/MODEL_SELECTION.md`. Obtain permitted local weights through the publisher's official export route, review licensing and provenance, record SHA256 and class names. Never load untrusted .pt files (deserialization risk). Roboflow listing does not establish checkpoint availability for your account. No external CCTV inference. No need for college footage to develop; independent authorized validation is still required.

```sh
python -m pip install -r requirements-ml.txt
python ml/audit_dataset.py --root private-data/sources/omr --approved
```

The audit assumes data.yaml and images/{train,val,test}, labels/{train,val,test}; adapt source layouts explicitly. It does not merge datasets or verify semantic labels. Use only approved, audited exports. Never treat missing boxes as negatives automatically.

## 3. Recorded-video baseline

In another terminal with the same virtual environment, place a trusted teacher-class Ultralytics-compatible .pt file and authorized video in `private-data/` and run:

```sh
python -m classpulse.infer --video private-data/lecture.mp4 --weights private-data/teacher.pt --approved --device mps --duration 3300 --interval 1
```

Use `--device cpu` if MPS is unsupported. The CLI samples decoded video timestamps, with an FPS fallback. Lecture zero is the first frame. Pass a room-specific `--calibration` file to enable directional doorway events. Absence, uncertainty and camera gaps are accounted separately. The dashboard reads local snapshots and SQLite report revisions.

## 4. Tests

```sh
python -m unittest discover -s tests -v
```

Official defaults: 5-minute grace, 15-minute absence decision, 5-minute end grace, 75% presence threshold. At 55 minutes, required presence is 41:15. Unknown coverage is kept separate from confirmed absence. The starter does not send email; the PDF lists delivery as Phase II. Use --preliminary for the optional ten-minute report.

## 5. Implemented foundations and integration limits

- `classpulse.timebase` normalizes relative, Unix, ISO-8601, and frame-index timestamps; aligns source clocks to lecture time; marks timestamp gaps; and defines recorded/live source interfaces.
- `classpulse.tracking` provides anonymous lecture-local IDs, observation history, bounded recovery, and a lazy optional ByteTrack adapter. A tracker package is not required for the dashboard.
- `classpulse.intelligence` aggregates temporal teacher-candidate evidence and reports unknown when confidence is low or candidates compete. Its scoring weights are heuristics, not calibrated probabilities.
- `classpulse.calibration` validates normalized teaching/seating polygons and a directional entrance/exit line. Start with `configs/calibration.example.json`; save room-specific values in the local dashboard settings.
- `classpulse.reporting` adds optional 10-minute preliminary review reports, idempotent event IDs, evidence references, and review state. Review and revision history persist in local SQLite storage.
- The dashboard includes overview, live snapshot, timetable, reports, model evaluation, and calibration views. Timetable and independent evaluation views stay empty until those sources are configured.

RTSP reconnect handling, a timetable source, a real ByteTrack backend and independent college evaluation remain pending.

See `docs/BUILD_LOG.md` for measured implementation status.

## M5 local verification and operator workflow

The supported dashboard command is:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1 --lifespan on
```

Open `http://127.0.0.1:8000`, check `/api/health`, then use Simulation only for generated scenarios. For Live monitoring, add an authorized local recording under `private-data/recordings`, choose the registered E02 model, select the appropriate CPU or MPS device, set the approval control only when use is authorized, and choose its matching timetable entry. Start one session, inspect source mode/device/status/coverage and reports, then stop or allow completion. Review the persisted final report and export it from Reports. Each lecture/session has separate identifiers; the assigned teacher remains timetable metadata and is not visually identity-verified.

M5 regression: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v` ran 188 tests: 188 passed, 0 failed, 0 skipped. One pre-existing Starlette/httpx deprecation warning was emitted. Inline dashboard JavaScript passed `node --check`. Browser verification was not run because local-origin browser permission was declined; see the manual acceptance checklist in `docs/POST_TRAINING_RUNBOOK.md`. Real authorized lecture accuracy and deployment/license readiness remain pending. E02 remains selected at the verified SHA-256; historical training/checkpoint provenance remains uncertain.

## Recording library (M5.1B)

Open **Recordings**, choose a video or drop one onto the drop area, and press **Upload video**. Use **Refresh library** to discover files inside `recording/`, `recordings/`, `private-data/recording/`, and `private-data/recordings/` (up to four nested levels). Uploads are stored in `private-data/recordings/uploads/`; the catalog is in `private-data/runtime/recordings.sqlite3`. Uploads are quarantined with authorization pending. Playback and recorded inference remain blocked: an operator checkbox does not establish institutional authorization. Exam diagnostics are not implemented. Files are not decoded during discovery or upload, so format validity is unverified until an authorized inspection path exists.

Uploads default to 2 GiB maximum and 10 GiB minimum free space; configure `CLASSPULSE_UPLOAD_MAX_BYTES` and `CLASSPULSE_UPLOAD_MIN_FREE_BYTES` in bytes. FastAPI's multipart parser may spool incoming data to the system temporary directory before the application copies it to private quarantine; ensure temporary storage has sufficient space. Browser verification remains pending.

The legacy `Monitor.start` method now rejects recorded sources even when `approved=True`; this closes a direct-call bypass. Recorded analysis, validation and playback remain unavailable until an authorization mechanism is implemented. Synthetic scripted monitoring remains available.
