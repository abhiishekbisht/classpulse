# ClassPulse AI — local competition starter

A portable **partial implementation**, not a competition-ready trained model. This package contains no footage or public dataset images. No cloud services or facial recognition.

## 1. Start the local dashboard

Use the existing project environment from `/Users/datalynx/Downloads/classpulse_starter`:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1 --lifespan on
```

Open http://127.0.0.1:8000. The server binds to loopback, initializes the ignored local SQLite runtime, and takes one process lock. Do not expose it to a network. Check `/api/health` for the selected registry, baseline profile, checkpoint digest, database and web assets. Startup hashes but does not deserialize model weights; the actual device is reported after successful neural inference. If startup fails, read the terminal error and resolve the stated runtime/database/lock issue. A missing or mismatched model is shown as degraded and actual inference will fail clearly; the app will not silently substitute a simulation.

Use **Simulation** for generated scenarios and **Recordings** for authorized local video previews. Validated recordings with lecture-analysis permission can open in Monitor and run the selected teacher model for an assigned dated occurrence. Reports retain distinct session, timetable lecture, event, confirmation and UTC publication information. The selected teacher name is timetable metadata and does not verify a person's identity. The dashboard shows current observed box coordinates when available, not a live image feed; it never extrapolates boxes through occlusion.

The timetable JSON can include `lecture_id`, `classroom_id`, `room`, `teacher`, `subject`, `start`, `end`, `source`, `camera_id`, and `monitoring_mode` (`recorded_neural` or `synthetic_demo`). Missing lecture IDs are generated on save; same-classroom overlaps and duplicate IDs are rejected. Saved timetable and runtime data remain under ignored `private-data/`.

## 2. Model and dataset acquisition

See `configs/sources.json` and `docs/MODEL_SELECTION.md`. Obtain permitted local weights through the publisher's official export route, review licensing and provenance, record SHA256 and class names. Never load untrusted .pt files (deserialization risk). Roboflow listing does not establish checkpoint availability for your account. No external CCTV inference. No need for college footage to develop; independent authorized validation is still required.

```sh
python -m pip install -r requirements-ml.txt
python ml/audit_dataset.py --root private-data/sources/omr --approved
```

The audit assumes data.yaml and images/{train,val,test}, labels/{train,val,test}; adapt source layouts explicitly. It does not merge datasets or verify semantic labels. Use only approved, audited exports. Never treat missing boxes as negatives automatically.

## 3. Recorded-video baseline

Generate a blank MP4 using the recording-library instructions below. In **Recordings**, validate it and choose **Preview video** to play it. For a test lecture, copy its printed recording ID into a **Timetable** entry and save. The following entry uses a two-second generated clip beginning 15 seconds into a 30-minute class.

```json
[{"lecture_id":"fixture-0900","date":"2026-12-08","timezone":"Asia/Kolkata","period":"1","room":"Fixture room","teacher":"Fixture assignment","start":"09:00","end":"09:30","source":"REPLACE_WITH_RECORDING_ID","capture_offset_seconds":15,"monitoring_mode":"recorded_neural"}]
```

Choose **Open in Monitor**, verify the occurrence and device, then **Start**. **Reports** shows the persisted summary. The API accepts `POST /api/monitor` with `recording_id`, `occurrence_id` and optional `device` (`mps` or `cpu`). The same source permission and validation checks apply to the CLI.

```sh
.venv/bin/python -m classpulse.infer --recording-id "$RECORDING_ID" --occurrence-id fixture-0900 --device mps
```

Capture offset is positive for clips that begin after class starts and negative for clips that begin before it. Supply it from a known alignment. Uncovered time counts as no data with unknown presence. The scheduled period is always the denominator. Published dated occurrences are immutable. Give a corrected occurrence a new ID. Undated legacy entries remain available for scripted use. The single worker rejects simultaneous starts and the timetable labels capacity-limited occurrences unmonitored.

Run the isolated generated-only HTTP acceptance check with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.verify_package_a --device mps`. It uses the selected E02 checkpoint, a temporary local catalog, real HTTP playback and monitoring, and a persisted summary. Use `--device cpu` for explicit CPU operation.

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

Open `http://127.0.0.1:8000`, check `/api/health`, and use Simulation for generated scenarios. Open Reports to review and export persisted reports. Each lecture/session has separate identifiers; the assigned teacher remains timetable metadata and is not visually identity-verified.

M5 regression: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v` ran 188 tests: 188 passed, 0 failed, 0 skipped. One pre-existing Starlette/httpx deprecation warning was emitted. Inline dashboard JavaScript passed `node --check`. Browser verification was not run because local-origin browser permission was declined; see the manual acceptance checklist in `docs/POST_TRAINING_RUNBOOK.md`. Real authorized lecture accuracy and deployment/license readiness remain pending. E02 remains selected at the verified SHA-256; historical training/checkpoint provenance remains uncertain.

## Recording library and playback

Open **Recordings** to upload a video or use **Refresh library** to discover files in `recording/`, `recordings/`, `private-data/recording/`, and `private-data/recordings/` (up to four nested levels). Discovery and upload register metadata only. Uploaded files go to `private-data/recordings/uploads/`. The catalog and validation results live in `private-data/runtime/recordings.sqlite3`.

### Try a blank recording

From the project root, use the project environment with the dependencies in `requirements-ml.txt`. The generator uses the local OpenCV FFmpeg H.264 encoder.

```sh
.venv/bin/python -m classpulse.recordings generate-blank
```

The command prints a stable recording ID and creates a two-second, 160 × 96 black MP4 at 8 FPS under `private-data/generated-recordings/`. Start the dashboard using the command in section 1. Open **Recordings**, refresh the library, choose **Validate video**, then **Preview video**. The native player supports seeking. The library shows validation errors beside the affected file. An uploaded copy receives its own institutional review status, even when its bytes match a generated fixture.

For API clients, use the same ID with `POST /api/recordings/{id}/validate`, `GET /api/recordings/{id}`, and `GET /api/recordings/{id}/media`. Validation checks the authorized checksum, decodes the first video frame, reads its dimensions and derives duration from the decoder's frame count and source FPS. This is a first-frame and source-timing check. The media endpoint supports HEAD and single byte ranges, including open-ended and suffix ranges. An invalid range returns 416 with the file size.

### Institutional permission review

Institutional recordings default to pending. A designated local reviewer must verify the institution's actual permission, issuer, covered recording, permitted uses and dates from genuine evidence. The software checks the review record, evidence bytes, time window, purposes and file association. Establishing that the issuer has authority and that the document grants these rights is the reviewer's responsibility.

After verification, the reviewer places the original evidence under `private-data/recording-authorizations/evidence/` and a UTF-8 JSON review record at `private-data/recording-authorizations/{id}.json`. Keep write access to that directory and the private catalog limited to the trusted local operator. Upload clients cannot create a review record. Use the following fields from the actual review.

| Field | Required value |
|---|---|
| `recording_id`, `recording_sha256` | Catalog ID and lowercase SHA-256 of the approved recording bytes |
| `institution`, `reviewed_by` | Issuing institution and name or identifier of the person who verified permission |
| `permission_verified` | JSON boolean `true` after the human review |
| `purposes` | JSON array containing the approved operations from `media_validation`, `local_playback` and `lecture_analysis` |
| `recording_kind` | Reviewer classification. Lecture analysis requires `lecture`; `exam` and `unknown` remain ineligible. |
| `valid_from`, `valid_until` | Timezone-qualified ISO 8601 timestamps, inclusive start and exclusive end |
| `evidence_file`, `evidence_sha256` | Filename within `evidence/` and lowercase SHA-256 of that nonempty document |

Validate and preview the reviewed recording using the same library actions. Playback requires successful validation of the current file and current permission for playback. Removing the review record revokes access on subsequent requests. Missing, expired or inconsistent evidence keeps institutional media locked. Analysis pins the validated file and rechecks permission while decoding. The legacy approval flag cannot authorize a file path.

Uploads default to 2 GiB maximum and 10 GiB minimum free space. Configure `CLASSPULSE_UPLOAD_MAX_BYTES` and `CLASSPULSE_UPLOAD_MIN_FREE_BYTES` in bytes. The multipart parser may spool to temporary storage before quarantine. Concurrent upload reservations and actual request-stream limits remain outstanding.
