# ClassPulse Studio 3.1 Architecture

## Runtime boundary

`classpulse.server` serves only the Studio and its current video-analysis APIs. It binds to loopback when launched with the documented command. `/legacy` and all former dashboard API paths are absent. Studio static assets are limited to `tokens.css`, `studio.css`, and `studio.js`.

The request path is:

```text
Studio UI
  ├─ Recording routes ─ RecordingCatalog ─ PostgreSQL repository
  ├─ Analysis routes ─ Monitor ─ Session ─ Hybrid G inference
  │                                  └─ bounded observation batches ─ PostgreSQL
  └─ Export route ─ Frame annotator ─ local H.264 MP4 + PostgreSQL output metadata
```

## Responsibilities

- `classpulse/server.py`: loopback API, upload boundaries, HTTP range playback, and route-level validation.
- `classpulse/database.py`, `models.py`, and `repositories.py`: SQLAlchemy engine, schema models, and database access.
- `migrations/`: Alembic schema history. Runtime startup checks PostgreSQL connectivity; it never creates or falls back to SQLite.
- `classpulse/recordings.py` and `recording_authorization.py`: safe local storage, checksum/fingerprint validation, and the preserved institutional restriction boundary.
- `classpulse/monitor.py`: one background video-analysis worker. A recording is analyzed on a standalone session without a timetable occurrence.
- `classpulse/session.py`: frame processing, tracking, role intelligence, progress snapshots, and bounded observation batching.
- `classpulse/detectors.py`, `fusion.py`, `tracking.py`, `intelligence.py`, `spatial.py`, `behavior.py`, `posture.py`, and `timebase.py`: retained computer-vision and timestamp components.
- `classpulse/annotator.py`: annotated H.264 MP4 rendering.
- `web/studio.html`, `studio.js`, `studio.css`, and `tokens.css`: the sole production interface.

## Storage and transaction boundaries

Videos and rendered MP4s stay on disk. PostgreSQL holds recording metadata and validation, analysis session lifecycle snapshots, sampled observations, and output metadata. Observation inserts are batched (25 samples per transaction) and indexed by session/frame and source timestamp. Application timestamps use `TIMESTAMPTZ`; source-video seconds are stored separately as numeric media time.

An analysis session is inserted before its worker starts. Progress snapshots are persisted at most once per second, with terminal state persisted immediately. Session-owned observations and outputs cascade on session deletion. A recording reference becomes null if recording metadata is deleted so analysis history can still be inspected; media files are not implicitly deleted by a database cascade.

## Inference boundary

Studio uses the selected E02 checkpoint and automatic Hybrid G profile. It preserves the configured 640px, 5 FPS, and preferred-device parameters. No timetable, teacher roster, or report object is required to run a video. Webcam AI and RTSP inference have no backend routes and are identified as unimplemented in the UI.

## Non-production research code

Historical experiment runners and research evidence remain in their existing locations where they are still used by model evaluation or reproducibility work. The Studio server does not import their dashboard, timetable, report-review, exam-diagnostics, simulation, or webcam inference routes.
