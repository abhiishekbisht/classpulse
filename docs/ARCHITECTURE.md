# ClassPulse — Current Architecture

> Verified against the tracked repository on the current `main` branch. This document replaces a historical React/Vite directory description. There is **no `frontend/` or React build** in the current application.

![ClassPulse data flow](assets/classpulse-architecture.svg)

## Application layout

```text
classpulse/
  api/                 FastAPI page and functional routers
  core/                Application settings, device policy and runtime configuration
  templates/           Current Jinja2 templates (base, studio, classrooms, timetable, reports, admin)
  static/
    css/               Stylesheets and Urbanist font declaration
    js/                Vanilla JavaScript application logic
    fonts/             Locally served Urbanist font assets
  server.py            FastAPI application, lifecycle, API and monitoring integration
  session.py           Recording analysis and teacher role/tracking decisions
  detectors.py         Person and teacher candidate inference
  fusion.py            Association of detector outputs (safety-gated)
  tracking.py          Track continuity and physical correspondence
  intelligence.py      Temporal teacher-role evidence
  presence.py          Presence-state processing
  ledger.py            Canonical mutually exclusive presence intervals
  punctuality.py       Scheduled lecture punctuality and departure logic
  canonical_reports.py / exception_reports.py / analysis_report.py
                       Persisted reports and evidence-backed exports
  database.py / models.py / repositories.py
                       PostgreSQL persistence
configs/               Model registries and tuning profiles
migrations/versions/    Alembic schema migrations
ml/                    Dataset and annotation tooling, experiments and evaluation
scripts/               Operational tests and benchmarks
tests/                 Unit, integration, regression and authorization tests
docs/                  Technical evidence, setup, acceptance records and diagram assets
artifacts/             Tracked asset_manifest.json only; weights are stored locally
```

## Data flow

1. An authorized recording or RTSP/RTSPS camera stream enters the recording/live-feed pipeline. Source timestamp validation distinguishes complete video, interruption and decoder failure.
2. The E02 teacher-candidate model and YOLO11n person detector produce independent evidence; configuration and local weight paths are described in [the root README](../README.md).
3. Fusion, ByteTrack, physical correspondence and teacher-role intelligence combine detections over time. Teacher role is an inference rather than identification of a named faculty member.
4. Presence intervals distinguish direct presence, tracking-supported presence, uncertainty, confirmed absence and missing observations. Unknown is never silently converted to absence.
5. Linked lecture occurrences apply time-based policy (arrival grace, attendance window, early-departure cutoff and presence criterion).
6. PostgreSQL stores recordings, session lifecycles, occurrences and report metadata. Evidence and media are served through authenticated routes.
7. Jinja2 and vanilla JavaScript render Studio, Classrooms, Timetable, Reports and restricted administration; current browser code is under `classpulse/static/js/`, not under `web/` or `frontend/`.

## Interface and routes

| Page | Route | Current template |
| --- | --- | --- |
| Login | `/login` | `classpulse/templates/login.html` |
| Studio | `/studio` | `classpulse/templates/studio.html` |
| Classrooms | `/classrooms` | `classpulse/templates/classrooms.html` |
| Timetable | `/timetable` | `classpulse/templates/timetable.html` |
| Reports & History | `/reports` | `classpulse/templates/reports.html` |
| Administrator accounts | `/admin/users` | `classpulse/templates/admin_users.html` |
| Storage administration | `/admin/storage` | `classpulse/templates/admin_storage.html` |

The legacy `/studio/webcam` path redirects to `/studio/upload`. Public signup is not offered.

## Technology

- Backend: Python, FastAPI, SQLAlchemy, Alembic and PostgreSQL.
- UI: Jinja2, vanilla JavaScript, CSS and locally served Urbanist font.
- Inference: Ultralytics YOLO11, ByteTrack, teacher-role evidence fusion, OpenCV and FFmpeg.
- Authentication: administrator roles, Argon2id password hashing and optional/required TOTP according to privilege and deployment mode.
- Devices: MPS on supported Apple GPUs; CPU fallback; CUDA is supported in code paths but not validated here on NVIDIA hardware.

## Deployment and readiness

See [Setup](SETUP.md), [Security](SECURITY.md), [Institutional pilot](INSTITUTIONAL_PILOT_GUIDE.md) and [Model card](MODEL_CARD.md). Field accuracy on unseen classroom CCTV and campus-scale concurrency remain unverified. Never represent controlled support coverage as identification precision. Use `CLASSPULSE_ENV=production` and the prescribed HTTPS origin for private deployments rather than reusing the local development command.

## Historical documents

Some older development notes in `docs/` describe the retired React/Vite and webcam stages. They are preserved for historical evidence, not current deployment instructions. Prefer this document and the root README for the present architecture.
