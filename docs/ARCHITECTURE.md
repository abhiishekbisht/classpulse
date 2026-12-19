# ClassPulse 1.0.0 — Architecture & Developer Guide

## 1. Directory Structure
```text
classpulse/
├── core/
│   └── config.py             # Centralized settings, APP_VERSION ("1.0.0"), model & storage defaults
├── api/
│   ├── pages.py              # "/" -> "/studio" redirect, React SPA routes, /assets/* serving
│   ├── classrooms.py         # Classroom CRUD, calibration, XLSX/CSV import endpoints
│   ├── timetable.py          # Schedule/occurrence CRUD, punctuality status/finalize, bulk import
│   └── reports.py            # Exception reports, review, history, consolidated exports, alerts
├── server.py                 # Thin FastAPI entry point, lifespan lock, health, upload/live/webcam/monitor
├── models.py                 # SQLAlchemy 2.x PostgreSQL models
├── database.py               # Engine & session configuration
├── repositories.py           # Recording & AnalysisSession persistence
├── classroom_timetable.py    # Classroom & Timetable repositories + overlap validation
├── bulk_import.py            # Zero-dependency XLSX/CSV parser/writer & transactional import
├── punctuality.py            # LecturePunctualityEngine & ScheduledLectureMonitor
├── exception_reports.py      # Idempotent ExceptionReport persistence & PDF/CSV/JSON export
├── lecture_history.py        # LectureHistoryRepository, daily consolidated exports, notifications
├── monitor.py / live_feed.py / webcam.py / progressive.py
├── detectors.py / tracking.py / intelligence.py / calibration.py / annotator.py
└── policy.py / recordings.py / recording_authorization.py / frame_folder.py
frontend/
├── index.html
├── vite.config.js            # Vite dev proxy (/api -> 127.0.0.1:8000) & production build (dist/)
├── package.json              # Lightweight React 19, React Router 7, Iconify, local Inter/JetBrains Mono
└── src/
    ├── App.jsx / main.jsx
    ├── layouts/AppLayout.jsx # Topbar, mobile drawer, notifications drawer, system dialog
    ├── components/           # AppIcon.jsx, Drawer.jsx, StatusBadge.jsx
    ├── hooks/                # useOverlayCanvas.js, useWebcamStream.js, useSystemStatus.js
    ├── pages/                # StudioPage.jsx, ClassroomsPage.jsx, TimetablePage.jsx, ReportsPage.jsx
    ├── services/api.js       # Shared Fetch API client preserving all FastAPI contracts
    └── styles/               # tokens.css, global.css, studio.css (Direction A: Precision Monitoring)
migrations/versions/          # Alembic 0001 through 0005
```

## 2. Data Flow
1. **Ingestion:** `Upload video` (`POST /api/recordings/upload` or `import-folder`), `Live feed` (`rtsp://...`), or `Webcam` (`getUserMedia` JPEG frames). Only one heavy inference worker runs at a time (`409 Conflict` mutual exclusion).
2. **Vision Pipeline:** `E02` (`640px`, `mps`) + `YOLO11n` (`640px`, `mps`) → `deduplicate_detections` → `UltralyticsByteTrackAdapter` + `TrackManager` → `TeacherIntelligence` (`hybrid_g`). Boxes render with 90/70 confidence bands while keeping role verification separate.
3. **Punctuality & Reporting:** Linked `LectureOccurrence`s feed `LecturePunctualityEngine` (`Policy`: `300s` grace, `900s` cutoff, `300s` end grace, `75%` minimum ratio) → idempotent `lecture_events` & `exception_reports` in PostgreSQL.

## 3. Frontend Developer Guide
- **Dev server (with HMR + `/api` proxy):** `cd frontend && npm run dev` (serves on `http://localhost:5173`).
- **Production build (served by FastAPI on port `8000`):** `cd frontend && npm run build` outputs to `frontend/dist/`.
- **Design System:** See [DESIGN.md](../DESIGN.md) for Direction A (`Precision Monitoring`) colour tokens, `4px/8px` spacing scale, typography (`Inter` + `JetBrains Mono`), and responsive rules.
- **Add an API route:** Add or extend an `APIRouter` under `classpulse/api/` and include it in `classpulse/server.py`.
- **Modify the database:** Update `classpulse/models.py`, create a new Alembic revision in `migrations/versions/`, and apply with `.venv/bin/alembic upgrade head`.

## Current readiness audit from `6f01cd0`

FastAPI serves the Jinja templates and modules in `classpulse/static/js`. The operational path is:

1. Studio validates a catalog recording and decodes frames on the source presentation clock. Live feed acquires frames over FFmpeg and timestamps them on a monotonic clock.
2. E02 supplies teacher-role evidence and YOLO11n supplies current person observations. Fusion and the physical tracker associate them before the temporal role selector evaluates a candidate.
3. The presence ledger stores direct, tracked, absent, uncertain, and missing-footage intervals. PostgreSQL stores the canonical observations and source ledger. Timetable projection applies the recording offset once and clips intervals at the occurrence boundaries.
4. The scheduled engine writes events and canonical exception reports under occurrence row locks. Stable report keys let provisional reports update in place. Report APIs and exports read the same stored evaluation. Historical reports without that evaluation retain their legacy path.
5. Session completion validates JSON, CSV, PDF, and available evidence before publishing report readiness. Report and evidence endpoints require an administrative session.

| Area | Verified finding and disposition |
| --- | --- |
| Teacher-role acquisition | Studio's upload endpoint selected G while the recorded comparison and system status used G3. Studio now selects the shared G3 baseline. The Mar31 trace showed a foreground candidate accumulating evidence while a smaller competing person fragmented into two track IDs. G3 now delays this acquisition only when recent competing evidence can support ambiguity. Published detector confidence remains the original E02 observation. |
| Duration and reports | The scheduled writer previously labeled a departure as an early end even after a return. Sparse historical timelines could also imply full absence. The scheduled writer now uses the canonical evaluator, and absent footage is explicitly included as No Data. |
| Schedule and live feed | A camera-less room could block all due starts, and consecutive periods waited for an extra tick. Recurring templates lacked automatic occurrence materialization. The single-worker scheduler now uses an occurrence-specific job ID, skips rooms without a camera, opens the next due job in the same tick, and resumes committed live observations with a gap for downtime. |
| Credentials and evidence | Production requires numeric addresses in configured camera networks. Classroom and live status responses omit camera query tokens. Exception details attach nearby captured evidence only after session, occurrence, and checksum verification. |
| Operations | The existing alert drawer displays stored lifecycle and timestamps. The system dialog exposes camera state, scheduled coverage, upcoming count, and measured free space. |
| Limits | The deployment still uses one inference worker. Legacy direct observation endpoints retain a compatibility evaluator. Independent CCTV accuracy, grouped schedule versioning, holiday exceptions, external egress enforcement, and simultaneous camera capacity remain open. |

The audit uses the existing 35-recording benchmark, the authorized Day25 and Mar31 comparison, the SCB5 validation scope documented in the model manifest, and controlled fixtures. The cached replay runs tracking and role inference on the original model predictions. Its wall time excludes neural inference.

The follow-up adds effective-date revisions for recurring slots, configurable institutional closure dates, and audited idle retention. The preview renderer keeps one latest frame and one prioritized evidence frame, including near scheduled deadlines. The deployment still requires authoritative institutional calendar data and an approved retention policy.

### Track-aware temporal presence

Recorded G3 and newly scheduled live and webcam sessions share an established lecturer association with timestamp-based role evidence. Direct presence requires a current teacher observation at the profile threshold. A lower or unavailable role score can retain tracking support when current geometry passes motion association and sufficient role evidence remains. The ledger can retrospectively revise a short, clean detection gap after a compatible return. It preserves missing footage and confirmed absence as separate states. Studio and exports consume the canonical observation and intervals. See [Temporal Presence Stability](TEMPORAL_PRESENCE_STABILITY_REPORT.md).
