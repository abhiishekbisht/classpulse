# ClassPulse

**Classroom teacher-presence monitoring and lecture reporting**

ClassPulse is a local-first application for reviewing authorized classroom recordings and monitoring configured camera streams. It combines computer vision, temporal tracking, classroom calibration, and scheduled lecture rules to create **evidence-supported** teacher-presence timelines and reports.

Built with **Python · FastAPI · Jinja2 · vanilla JavaScript · PostgreSQL · Ultralytics YOLO11 · ByteTrack**.

> **Project status:** Evaluation-stage software. Automated integration tests and controlled video/RTSP trials have been conducted, but teacher-role accuracy on independently reviewed institutional CCTV footage and campus-scale capacity have **not** been established. Model output is not proof of a named individual's identity.

![ClassPulse Monitoring Studio with the recording workspace and detection controls](docs/assets/screenshots/studio.webp)

*Monitoring Studio before loading a recording.*

## Key features

The current application has four primary navigation pages, plus administrative controls in the authenticated profile menu.

| Area | What you can do |
| --- | --- |
| **Studio** (`/studio`) | Upload and analyze authorized recordings; view source-time-aligned detections, teacher-role observations, presence timeline, status, and annotated-video exports. Connect a configured live camera feed. |
| **Classrooms** (`/classrooms`) | Register classrooms and cameras, manage calibration regions, and prepare rooms for scheduled monitoring. |
| **Timetable** (`/timetable`) | Manage dated and recurring lecture occurrences and monitoring-policy settings. |
| **Reports** (`/reports`) | Open **Video Summaries** (default), **Class Start Reports**, **Early End Reports**, **All Exceptions**, and **Lecture History**. Review evidence and export supported PDF/CSV/JSON reports. |
| **Administration** (`/admin/users`, `/admin/storage`) | Manage permitted accounts, security settings, retention, and storage under role-based authorization. |

A standalone uploaded video produces a session analysis; **scheduled Class Start/Early End decisions require a linked lecture occurrence**. The application preserves saved evidence when video decoding fails or an analysis is interrupted instead of silently claiming complete monitoring.

## Screenshot showcase

### Completed session analysis

![Session analysis with supported presence, uncertainty, monitoring coverage and source timeline](docs/assets/screenshots/analysis.webp)

*Actual results for a standalone evaluation clip. The screenshot shows the calculated durations and timeline with the evidence gallery outside the crop.*

### Video Summaries

![Reports dashboard filtered to the evaluation recording](docs/assets/screenshots/reports.webp)

*Video Summaries opens by default. Saved sessions expose their report status, export formats, and a link back to Studio.*

The detection overlay is available in Studio with authorized recordings. These screenshots exclude classroom footage.

## How teacher detection works

The recorded-video pipeline uses a teacher-candidate detector, a general person detector, association/tracking, and temporal role evidence. It does **not** require a uniform or a teacher-photo roster, but it also cannot guarantee that the selected person is the correct lecturer.

| Status | Meaning |
| --- | --- |
| Direct presence | Current visual evidence supports the teacher-role candidate. |
| Tracking-supported presence | Bounded continuity evidence supports the previously established track. |
| Unknown / uncertain | Teacher role or continuity cannot be resolved reliably. |
| Confirmed absence | The configured policy has sufficient evidence of departure/absence. |
| No Data | Camera or valid video observations are unavailable; **not** a teacher absence. |

The system keeps unknown footage distinct from absence. It should not treat a blackboard close-up or temporary occlusion as a confirmed departure. Punctuality and presence ratios use the configured lecture policy, with provisional and final report states where appropriate.

## Technical architecture

![ClassPulse architecture showing video intake, detection, temporal evidence, and reports](docs/assets/classpulse-architecture.svg)

## Technology stack

| Layer | Tools |
| --- | --- |
| Application and browser UI | Python, FastAPI, Jinja2, vanilla JavaScript, WebSockets |
| Video and computer vision | OpenCV, FFmpeg, Ultralytics YOLO11, ByteTrack |
| Persistence and migrations | PostgreSQL, SQLAlchemy, Alembic |
| Verification | pytest, Pyright, Playwright and Chrome |

## Installation and configuration

- **Python 3.11+** (the project was primarily tested with Python 3.11 on Apple Silicon).
- **PostgreSQL 15+** with a database and application role created locally.
- **FFmpeg / ffprobe** installed and available on `PATH` for video validation, streams, and exports.
- Project-approved **local model checkpoints**, placed at the exact registered paths below.
- An authorized recording or an approved camera feed for analysis.

**Platform support:** The verified local development environment is an Apple Silicon Mac (M2, 8 GB). CPU inference can be selected when acceleration is unavailable; MPS is for supported Apple GPUs and CUDA is for supported NVIDIA GPUs. Installation and sustained inference on Windows/Linux have **not** been fully validated. Do not assume a clone is immediately runnable without database and checkpoint provisioning.

## Quick start (macOS / Linux shell)

```bash
git clone https://github.com/abhiishekbisht/classpulse.git
cd classpulse

python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-ml.txt

cp .env.example .env
# Edit .env with your local PostgreSQL role, password, host and database.
# Create that role/database in PostgreSQL before running migrations.

.venv/bin/alembic upgrade head

# Interactive admin ID and hidden password prompt.
CLASSPULSE_EVALUATION_MODE=0 .venv/bin/python -m classpulse.cli create-super-admin

# Local development only: HTTP cookies are not for public deployment.
CLASSPULSE_EVALUATION_MODE=0 CLASSPULSE_DEV_HTTP_COOKIES=1 \
  .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
```

Open **http://127.0.0.1:8000/login**, sign in, and complete any required authenticator-based MFA enrollment. Start at **http://127.0.0.1:8000/studio**.

> Never commit your filled `.env`, database backups, MFA secrets, recording evidence, or institutional CCTV footage. For HTTPS/proxy and institutional monitoring, follow [the setup runbook](docs/SETUP.md) and [the pilot guide](docs/INSTITUTIONAL_PILOT_GUIDE.md); the localhost command above is not a public deployment recipe.

## Model checkpoint requirements

| Registry | Required local file |
| --- | --- |
| [Teacher detector](configs/selected-model.json) | `artifacts/models/trained/teacher_yolo11n_E02.pt` |
| [Person detector](configs/person_detector.json) | `artifacts/models/yolo11n.pt` |

The registries contain expected SHA-256 hashes; verify files before inference. The **project-specific trained teacher checkpoint is not bundled or offered as an automatic download**. Obtain it from an authorized project custodian. The person-detector registry documents its upstream provenance, but its license and permitted use must still be reviewed. Without both valid checkpoints, a fresh clone can install the app but cannot reproduce Hybrid G3 inference.

For the default/experimental tracking distinction, see [model and evaluation notes](docs/V4_FIELD_ACCURACY_EVALUATION.md). Experimental 3-second occlusion recovery is opt-in; the default short-gap policy remains unchanged. Do not turn on experimental identity-association changes without validation.

## Suggested evaluator walkthrough

1. Sign in and open **Studio** with a known-good, authorized classroom recording.
2. Review analysis completion, source video time, teacher-role overlay and presence timeline. Explain uncertain and missing footage honestly.
3. Open **Classrooms** to show camera configuration and calibrated teaching/entrance regions.
4. Open **Timetable** and explain scheduled occurrences and the configurable grace/presence policy.
5. Open **Reports** (Video Summaries first); inspect an existing session and, for a **linked scheduled fixture**, Class Start/Early End reports, then export evidence.
6. Reopen a saved analysis after page reload. Never use a known corrupt source as proof of full-duration processing.

See [DEMO_GUIDE.md](docs/DEMO_GUIDE.md) for a short live demonstration sequence.

## Repository structure — verified from `main`

This is the actual tracked root layout, not the older React/Vite layout described by historical drafts.

```text
classpulse/
├── .env.example
├── .gitignore
├── README.md
├── CHANGELOG.md
├── DESIGN.md
├── alembic.ini
├── constraints-mac-arm64.txt
├── artifacts/
│   └── asset_manifest.json          # Model provenance; actual checkpoints are untracked
├── classpulse/
│   ├── api/                         # FastAPI routes
│   ├── core/                        # Settings and application configuration
│   ├── static/                      # Current CSS, JavaScript, and local fonts
│   ├── templates/                   # Current Jinja2 pages
│   └── ...                          # Detection, tracking, ledger, policies, reports
├── configs/                         # Model registries, research and policy profiles
├── docs/
│   └── assets/                      # Architecture diagram and Studio screenshots
├── migrations/
│   └── versions/                    # Alembic migrations
├── ml/                              # Annotation, training and evaluation utilities
├── scripts/                         # Operational scripts and evaluation probes
├── tests/                           # Regression, inference and security tests
├── pytest.ini
├── pyrightconfig.json
├── requirements.txt
├── requirements-ml.txt
├── requirements-dev.txt
└── requirements-research.txt
```

No `frontend/`, `web/`, `.vscode/`, `.idea/` or checked-in model-weight files exist in the current branch. Historical files in `docs/` are retained for evaluation provenance rather than removed speculatively.

## Testing and evaluation

For the complete test suite, use a **disposable** PostgreSQL database named with a `_test` suffix. Test fixtures may require loopback RTSP, FFmpeg, and registered model checkpoints.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
# Provision/migrate a separate classpulse_test database first.
# For RTSP integration tests, start the local fixture in another terminal:
# bash scripts/rtsp_fixture.sh

CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test \
  .venv/bin/python -m pytest -q
```

This README does **not** claim tests were run by the README change itself. See the committed [acceptance reports](docs/FINAL_ACCEPTANCE_REPORT.md) and [submission playback audit](docs/SUBMISSION_PLAYBACK_AUDIT.md) for prior results and known source-decoding failures.

## Security, privacy and limitations

- Start production with a freshly provisioned database. Production disables evaluation mode and account seeding. Accounts already created in an evaluation database remain stored there and can still authenticate with their existing passwords if that database is reused.
- No public signup. Super-admin provisioning is a local CLI operation; privileged access uses password controls, TOTP MFA, session management and audit records. See [Security](docs/SECURITY.md).
- Camera credentials, recordings, model weights, reports, generated artifacts and local datasets are intentionally outside the tracked source tree.
- Real-world teacher-role precision/recall, temporal identity continuity on unseen footage, and multi-camera campus-scale throughput require further independent verification.
- Preserved `Unknown` and `No Data` intervals must not be silently reclassified as attendance or absence.
- Model and dataset licensing must be checked independently. **No standalone repository license is currently included**; do not assume redistribution rights for the code, checkpoints, or third-party footage.

## Documentation

[Setup & operations](docs/SETUP.md) · [Demo](docs/DEMO_GUIDE.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API_REFERENCE.md) · [Security](docs/SECURITY.md) · [Model card](docs/MODEL_CARD.md) · [Evaluation](docs/V4_FIELD_ACCURACY_EVALUATION.md) · [Disaster recovery](docs/DISASTER_RECOVERY.md)

---

**ClassPulse** — evidence-supported classroom monitoring for academic evaluation and controlled institutional pilots.
