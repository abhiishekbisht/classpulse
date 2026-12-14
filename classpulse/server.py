"""Local session dashboard and report review API."""
from contextlib import asynccontextmanager
import hashlib
import os
import fcntl
import re
import json
from pathlib import Path
from dataclasses import asdict
import sys
from typing import Literal
from datetime import date as CalendarDate, datetime, timezone
from .occurrences import bounds, get_occurrence, save_rows, scheduled_duration, timetable_rows
from .ledger import Ledger
from .webcam import WebcamInferenceManager
from .evidence import EvidenceError, EvidenceStore, is_expired
from typing import Any
import uuid
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from .scenarios import snapshot as scenario_snapshot
from .calibration import CameraCalibration
from .reporting import EvidenceRecord, ReviewStatus, build_official_report_fields
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT=Path(__file__).resolve().parents[1]
@asynccontextmanager
async def single_worker(app: FastAPI):
    runtime = ROOT / "private-data" / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    with (runtime / "dashboard.lock").open("a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another dashboard worker owns this project. Use --workers 1.") from exc
        try:
            try:
                with ledger.transaction():
                    pass
            except Exception as exc:
                raise RuntimeError(f"Cannot initialize local report database at {ledger.path}: {exc}") from exc
            yield
        finally:
            with monitor.lock:
                if monitor.worker and monitor.worker.is_alive():
                    monitor.active.cancel.set()
                    monitor.worker.join()
            with exam_runner.lock:
                if exam_runner.worker and exam_runner.worker.is_alive():
                    if exam_runner.cancel:
                        exam_runner.cancel.set()
                    exam_runner.worker.join()


app=FastAPI(title='ClassPulse AI', lifespan=single_worker)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]', 'testserver'])
ledger = Ledger(ROOT/'private-data'/'runtime'/'reports.sqlite3')
webcam_manager = WebcamInferenceManager(ROOT)

def _is_allowed_upload_origin(request) -> bool:
    """Allow direct same-origin loopback browser uploads on any local dashboard port."""
    origin = request.headers.get('origin')
    if not origin:
        return True
    from urllib.parse import urlparse
    parsed = urlparse(origin)
    if parsed.scheme != 'http' or parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}:
        return False
    host = (request.headers.get('host') or '').strip()
    return not host or parsed.netloc == host


class _UploadLimitExceeded(Exception):
    pass


@app.middleware('http')
async def upload_request_limit(request, call_next):
    if request.url.path == '/api/recordings/upload' and request.method == 'POST':
        from starlette.responses import JSONResponse
        if not _is_allowed_upload_origin(request):
            return JSONResponse({'detail':'Upload origin is not permitted'}, status_code=403)
        try:
            length = int(request.headers.get('content-length', ''))
        except ValueError:
            return JSONResponse({'detail':'Content-Length required for upload'}, status_code=411)
        limit = min(int(os.environ.get('CLASSPULSE_UPLOAD_MAX_BYTES', str(2 * 1024**3))), MAX_RECORDING_BYTES)
        if length < 0 or length > limit + 65536:
            return JSONResponse({'detail':'Upload exceeds configured size limit'}, status_code=413)
        raw_receive = request._receive
        received = 0
        exceeded = False

        async def bounded_receive():
            nonlocal received, exceeded
            message = await raw_receive()
            if message.get('type') == 'http.request':
                received += len(message.get('body') or b'')
                if received > limit + 65536:
                    exceeded = True
                    raise _UploadLimitExceeded()
            return message

        request._receive = bounded_receive
        try:
            response = await call_next(request)
        except _UploadLimitExceeded:
            return JSONResponse({'detail':'Upload exceeds configured size limit'}, status_code=413)
        if exceeded:
            return JSONResponse({'detail':'Upload exceeds configured size limit'}, status_code=413)
        return response
    return await call_next(request)

def startup_health():
    """Read-only local preflight; never deserializes or executes model weights."""
    issues=[]
    selected=None
    try:
        selected=json.loads((ROOT/'configs'/'selected-model.json').read_text())
        version=selected['version']
        registered=json.loads((ROOT/'configs'/'models'/f'{version}.json').read_text())
        for key in ('identifier','version','backend','checkpoint','label','sha256'):
            if selected.get(key)!=registered.get(key):
                issues.append(f"Selected model field {key!r} differs from registry; reselect the registered version.")
        checkpoint=(ROOT/selected['checkpoint']).resolve()
        if not checkpoint.is_relative_to(ROOT.resolve()):
            issues.append("Selected checkpoint resolves outside the project; correct configs/selected-model.json.")
        elif not checkpoint.is_file():
            issues.append(f"Selected checkpoint is missing: {checkpoint}")
        elif selected.get('sha256'):
            with checkpoint.open('rb') as stream:
                actual=hashlib.file_digest(stream,'sha256').hexdigest()
            if actual!=selected['sha256']:
                issues.append("Selected checkpoint SHA-256 does not match the registry; restore the trusted checkpoint before inference.")
    except (OSError,KeyError,TypeError,ValueError,json.JSONDecodeError) as exc:
        issues.append(f"Model selection preflight failed: {exc}; inspect configs/selected-model.json and configs/models/.")
    requested_device='unavailable'
    try:
        from .inference_config import load_profiles
        profile_path=ROOT/'configs'/'inference_profiles.json'
        profile_data=json.loads(profile_path.read_text())
        baseline,_=load_profiles(profile_path)
        requested_device=profile_data.get('defaults',{}).get('preferred_device','cpu')
        if not baseline:
            issues.append("No baseline inference profile is configured.")
    except (OSError,KeyError,TypeError,ValueError,json.JSONDecodeError) as exc:
        issues.append(f"Inference profile preflight failed: {exc}; inspect configs/inference_profiles.json.")
    for asset in (ROOT/'web'/'studio.html',ROOT/'web'/'tokens.css',ROOT/'web'/'studio.css',ROOT/'web'/'studio.js',
                  ROOT/'web'/'index.html',ROOT/'web'/'guide.html',ROOT/'web'/'styles.css',ROOT/'web'/'app.js'):
        if not asset.is_file():
            issues.append(f"Required web asset is missing: {asset}")
    if sys.version_info < (3,11):
        issues.append("Use the project virtual environment with Python 3.11 or newer.")
    return dict(status="ready" if not issues else "degraded",issues=issues,
                selected_model=selected.get('version') if selected else None,
                checkpoint_sha256=selected.get('sha256') if selected else None,
                requested_device=requested_device,
                actual_device="Reported after first successful model inference; weights are not loaded during startup.",
                database=str(ledger.path),database_initialized=ledger.path.is_file())

@app.get('/api/health')
def health():
    return startup_health()

@app.get('/')
def index():
    return FileResponse(ROOT/'web'/'studio.html')

@app.get('/legacy')
def legacy_index():
    return FileResponse(ROOT/'web'/'index.html')

@app.get('/static/{asset_name}')
def web_asset(asset_name: str):
    if asset_name not in {'styles.css', 'app.js', 'tokens.css', 'studio.css', 'studio.js'}:
        raise HTTPException(404, 'Asset not found')
    path = ROOT / 'web' / asset_name
    if not path.is_file():
        raise HTTPException(404, 'Asset not found')
    media = 'text/css; charset=utf-8' if asset_name.endswith('.css') else 'application/javascript; charset=utf-8'
    return FileResponse(path, media_type=media)

@app.get('/api/demo')
def demo(scenario: str = "early-return"):
    try:
        return scenario_snapshot(scenario)
    except KeyError as exc:
        raise HTTPException(404, "Unknown simulation") from exc

@app.get('/api/session')
def session():
    path=ROOT/'private-data'/'runtime'/'latest.json'
    if not path.exists():
        raise HTTPException(404,'No inference session has been run')
    try:
        value=json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(500,'Stored session snapshot is unreadable; inspect private-data/runtime/latest.json and start a new session after recovery') from exc
    if not isinstance(value, dict) or not value.get('session_id') or not value.get('lifecycle'):
        raise HTTPException(500,'Stored session snapshot is incomplete; inspect private-data/runtime/latest.json and start a new session')
    return value

@app.get('/api/calibration')
def get_calibration():
    path = ROOT/'configs'/'calibration.json'
    if not path.exists():
        return {'configured':False,'message':'No camera calibration is configured. Spatial assumptions are disabled.'}
    return json.loads(path.read_text())

@app.put('/api/calibration')
def save_calibration(value: dict[str, Any]):
    try:
        normalized = CameraCalibration.from_dict(value).to_dict()
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise HTTPException(422, f'Invalid calibration: {exc}') from exc
    result = {key: value[key] for key in ('room','coordinate_space') if isinstance(value.get(key),str)}
    result.update(normalized)
    path = ROOT/'configs'/'calibration.json'
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as temporary:
        json.dump(result, temporary, indent=2, allow_nan=False)
    Path(temporary.name).replace(path)
    return dict(result, configured=True)

@app.get('/api/timetable')
def timetable():
    entries = timetable_rows(ROOT)
    active = monitor.active
    busy = bool(monitor.worker and monitor.worker.is_alive())
    statuses = {}
    now = datetime.now(timezone.utc)
    for row in entries:
        if not row.get("date"):
            continue
        start, end = bounds(row)
        state = "Unmonitored" if start <= now < end else "No current worker"
        if active and active.metadata.get("lecture_id") == row["lecture_id"]:
            state = active.phase.value
        elif start <= now < end and busy:
            state = "Unmonitored (worker capacity)"
        elif now < start:
            state = "Scheduled"
        statuses[row["lecture_id"]] = state
    return dict(configured=bool(entries), entries=entries, statuses=statuses,
                message=f"{len(entries)} timetable entries")


@app.get('/api/evaluation')
def evaluation():
    selected_path = ROOT / 'configs' / 'selected-model.json'
    if not selected_path.is_file():
        return {
            'available': False,
            'metrics': None,
            'independent_field_evaluation': {'available': False, 'message': 'Independent college evaluation pending (F03).'},
            'message': 'Selected model registry missing; no evaluation results available.',
        }
    try:
        selected = json.loads(selected_path.read_text())
        version = selected['version']
        reg_path = ROOT / 'configs' / 'models' / f'{version}.json'
        details = json.loads(reg_path.read_text()) if reg_path.is_file() else selected
        metrics = details.get('metrics') or selected.get('metrics') or {}
        std = metrics.get('standard') or {}
        op = metrics.get('operating_point') or {}
        prov = metrics.get('provenance') or {}
        msg = (
            f"Selected {version}: SCB5 validation ({std.get('images', 0)} images / "
            f"{std.get('ground_truth_instances', 0)} teacher instances) "
            f"Precision {std.get('precision', 0)*100:.2f}%, Recall {std.get('recall', 0)*100:.2f}%, "
            f"mAP50 {std.get('map50', 0)*100:.2f}%, mAP50–95 {std.get('map50_95', 0)*100:.2f}%. "
            f"Independent unseen college evaluation remains pending."
        )
        release_benchmark = None
        bench_path = ROOT / 'artifacts' / 'research' / 'D1_release_benchmark' / 'benchmark_summary.json'
        if bench_path.is_file():
            try:
                release_benchmark = json.loads(bench_path.read_text())
            except (OSError, json.JSONDecodeError):
                release_benchmark = None
        profile_info = {}
        prof_path = ROOT / 'configs' / 'inference_profiles.json'
        if prof_path.is_file():
            try:
                prof_data = json.loads(prof_path.read_text())
                base_id = prof_data.get('defaults', {}).get('baseline', 'baseline')
                base_prof = next((p for p in prof_data.get('profiles', []) if p.get('id') == base_id), None)
                if base_prof:
                    profile_info = {
                        'baseline_profile': base_prof,
                        'profile_digest': hashlib.sha256(
                            json.dumps(base_prof, sort_keys=True, separators=(',', ':')).encode()
                        ).hexdigest(),
                    }
            except (OSError, json.JSONDecodeError):
                profile_info = {}
        return {
            'available': bool(std or op),
            'selected_model': {
                'identifier': details.get('identifier'),
                'version': version,
                'checkpoint': details.get('checkpoint'),
                'sha256': details.get('sha256'),
            },
            'metrics': metrics,
            'metric_semantics': {
                'headline_requires_all_frame_denominator': True,
                'selective_accuracy_definition': 'correct / known_decisions (abstained frames excluded)',
                'decision_coverage_definition': 'known_decisions / total_frames',
                'correct_over_all_frames_definition': 'correct / total_frames (abstentions counted against all-frame completeness)',
                **profile_info,
            },
            'release_benchmark': release_benchmark,
            'independent_field_evaluation': {
                'available': False,
                'status': prov.get('independent_college_accuracy', 'not evaluated'),
                'message': 'Independent unseen institutional classroom accuracy, specificity, and lecture-level error remain pending (F03).',
            },
            'message': msg,
        }
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            'available': False,
            'metrics': None,
            'independent_field_evaluation': {'available': False, 'message': 'Independent college evaluation pending.'},
            'message': f'Unable to read selected model metrics: {exc}',
        }

@app.get('/api/reports')
def reports(source: Literal["demo", "actual","monitor"] = "demo", scenario: str = "early-return"):
    snapshot = monitor.status() if source == "monitor" else demo(scenario) if source == "demo" else session()
    session_id = snapshot.get("session_id")
    if not session_id:
        raise HTTPException(409, "Legacy recording lacks a session identifier")
    if source != "demo":
        return {"reports": ledger.current(session_id)}
    return {"reports": ledger.sync(session_id, snapshot["reports"],
                                    lecture_id=snapshot.get("lecture_id",session_id),
                                    source_mode=snapshot.get("source_mode","synthetic_demo"))}


@app.get('/api/reports/{report_id}/history')
def history(report_id: str):
    return ledger.history(report_id)

@app.post('/api/reports/{report_id}/review')
def review_report(report_id: str, value: dict[str, Any]):
    try:
        status = ReviewStatus(value['status'])
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, 'Provide a valid review status') from exc
    try:
        record = ledger.amend(report_id, review_status=status.value, reviewer_note=str(value.get('note', '')))
    except KeyError as exc:
        raise HTTPException(404, 'Report not found; refresh the report list') from exc
    return record

@app.post('/api/reports/{report_id}/evidence')
def attach_evidence(report_id: str, value: dict[str, Any]):
    try:
        evidence = EvidenceRecord(evidence_id=str(value['evidence_id']),
                                  event_at=float(value['event_at']),
                                  source=str(value['source']), reference=str(value['reference']),
                                  content_sha256=value.get('content_sha256'), note=str(value.get('note', '')))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(422, f'Invalid evidence metadata: {exc}') from exc
    payload = asdict(evidence)
    payload['stored_image'] = False
    try:
        ledger.amend(report_id, attachment=payload)
    except KeyError as exc:
        raise HTTPException(404, 'Report not found') from exc
    return {'report_id': report_id, 'evidence_id': evidence.evidence_id, 'attached': True}


def _authorize_evidence(evidence_id: str) -> dict[str, Any]:
    record = ledger.get_evidence(evidence_id)
    if record is None:
        raise HTTPException(404, 'Evidence frame not found')
    if is_expired(record.get('expires_at_utc')):
        raise HTTPException(410, 'Evidence retention period has expired.')
    recording_id = record.get('recording_id')
    if recording_id:
        recording_catalog().require_evidence_access(recording_id)
    elif record.get('source_mode') != 'application_generated_test':
        raise HTTPException(403, 'Evidence retrieval requires recording authorization.')
    return record


@app.get('/api/evidence/{evidence_id}')
def evidence_metadata(evidence_id: str):
    record = _authorize_evidence(evidence_id)
    return {
        'evidence_id': record['evidence_id'],
        'session_id': record['session_id'],
        'report_id': record['report_id'],
        'report_revision': record['report_revision'],
        'recording_id': record.get('recording_id'),
        'source_mode': record.get('source_mode'),
        'frame_role': record['frame_role'],
        'event_type': record['event_type'],
        'source_timestamp': record['source_timestamp'],
        'source_pts_seconds': record.get('source_pts_seconds'),
        'frame_index': record.get('frame_index'),
        'captured_at_utc': record['captured_at_utc'],
        'expires_at_utc': record.get('expires_at_utc'),
        'content_type': record['content_type'],
        'byte_size': record['byte_size'],
        'content_sha256': record['content_sha256'],
        'stored_image': bool(record.get('stored_image')),
        'image_url': f"/api/evidence/{record['evidence_id']}/image",
    }


@app.get('/api/evidence/{evidence_id}/image')
def evidence_image(evidence_id: str):
    record = _authorize_evidence(evidence_id)
    try:
        payload = EvidenceStore(ledger.path.parent).load_image_bytes(record)
    except EvidenceError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return Response(
        content=payload,
        media_type=record.get('content_type', 'image/png'),
        headers={
            'Cache-Control': 'private, no-store',
            'Cross-Origin-Resource-Policy': 'same-origin',
            'X-Content-Type-Options': 'nosniff',
            'ETag': f'"{record["content_sha256"]}"',
        },
    )


@app.get('/api/reports/{report_id}/export')
def export_report(report_id: str, format: Literal['json','csv','html'] = 'json'):
    import csv
    import html
    import io
    from fastapi.responses import HTMLResponse, PlainTextResponse
    revisions = ledger.history(report_id)
    if not revisions:
        raise HTTPException(404, 'Unknown report')
    if format == 'json':
        return revisions
    headings = (
        'Revision', 'Session ID', 'Lecture ID', 'Source mode', 'Report',
        'Event seconds', 'Confirmed source seconds', 'Generated source seconds',
        'Published UTC', 'Date', 'Period', 'Room', 'Teacher',
        'Scheduled start', 'Scheduled end', 'Actual start', 'Minutes late',
        'Actual end', 'Minutes ended early', 'Return time',
        'Present minutes', 'Duration minutes', 'Presence percent',
        'Presence ratio', '75% criterion', 'Start status', 'End status',
        'Status', 'Effective judgment', 'Requires human review',
        'When generated', 'Review', 'Evidence',
    )
    rows = []
    for r in revisions:
        off = r.get('official_fields') or build_official_report_fields(r)
        ev_summary = [
            {
                'evidence_id': e.get('evidence_id'),
                'frame_role': e.get('frame_role'),
                'source_timestamp': e.get('source_timestamp'),
                'content_sha256': e.get('content_sha256'),
                'stored_image': bool(e.get('stored_image')),
            }
            for e in r.get('evidence', [])
        ]
        rows.append((
            r['revision'], r.get('session_id'), r.get('lecture_id'), r.get('source_mode'),
            r['report']['type'], r['report']['event_at'], r['report'].get('confirmed_at'),
            r['report'].get('generated_at'), r.get('published_at_utc'),
            off.get('date'), off.get('period'), off.get('room'), off.get('teacher'),
            off.get('scheduled_start'), off.get('scheduled_end'),
            off.get('actual_start'), off.get('minutes_late'),
            off.get('actual_end'), off.get('minutes_early'), off.get('return_time'),
            off.get('present_minutes'), off.get('scheduled_duration_minutes'),
            off.get('presence_percent'), off.get('presence_ratio'),
            off.get('meets_75_criterion'), off.get('start_status'), off.get('end_status'),
            r['report']['status'], off.get('effective_judgment_status'),
            bool(off.get('requires_human_review')),
            off.get('when_generated_rule'),
            r['review_status'], json.dumps(ev_summary),
        ))
    if format == 'html':
        body = ''.join('<tr>' + ''.join('<td>' + html.escape(str(v if v is not None else '—')) + '</td>' for v in row) + '</tr>' for row in [headings, *rows])
        latest = revisions[-1].get('official_fields') or build_official_report_fields(revisions[-1])
        notice = (
            f"<p style='background:#fef3c7;border:1px solid #f59e0b;padding:8px;'><strong>Human Review Required:</strong> {html.escape(str(latest.get('provisional_notice')))}</p>"
            if latest.get('requires_human_review')
            else ""
        )
        summary_items = ''.join(
            f"<li><strong>{html.escape(k)}:</strong> {html.escape(str(v if v is not None else '—'))}</li>"
            for k, v in (
                ('Lecture ID', latest.get('lecture_id')),
                ('Date / Period / Room', f"{latest.get('date') or '—'} / {latest.get('period') or '—'} / {latest.get('room') or '—'}"),
                ('Assigned teacher', latest.get('teacher')),
                ('Scheduled window', f"{latest.get('scheduled_start') or '—'} – {latest.get('scheduled_end') or '—'}"),
                ('Report', f"{latest.get('report_type')} · {latest.get('effective_judgment_status') or latest.get('status')}"),
                ('Published UTC', latest.get('published_at_utc')),
            )
        )
        return HTMLResponse(
            '<!doctype html><meta charset="utf-8"><title>ClassPulse report</title>'
            '<h1>ClassPulse Official Report</h1>'
            f'{notice}<ul>{summary_items}</ul>'
            f'<h2>Revision History</h2><table>{body}</table>'
        )
    output = io.StringIO()
    csv.writer(output).writerows([headings, *rows])
    return PlainTextResponse(output.getvalue(), media_type='text/csv')


@app.get('/api/history')
def session_history():
    return ledger.list_sessions(limit=100)


@app.get('/api/history/{session_id}')
def session_history_detail(session_id: str):
    snap = ledger.get_session(session_id)
    reports_list = ledger.current(session_id)
    events_list = ledger.events(session_id)
    evidence_rows = ledger.session_evidence(session_id)
    if snap is None and not reports_list and not events_list:
        raise HTTPException(404, 'Historical session not found')
    catalog = recording_catalog()
    evidence_out = []
    for item in evidence_rows:
        authorized = False
        auth_detail = 'Authorization required'
        if not is_expired(item.get('expires_at_utc')):
            rec_id = item.get('recording_id')
            if rec_id:
                try:
                    catalog.require_evidence_access(rec_id)
                    authorized = True
                    auth_detail = 'Authorized'
                except RecordingError as exc:
                    auth_detail = str(exc)
            elif item.get('source_mode') == 'application_generated_test':
                authorized = True
                auth_detail = 'Generated test fixture'
        else:
            auth_detail = 'Retention expired'
        evidence_out.append({
            'evidence_id': item['evidence_id'],
            'report_id': item['report_id'],
            'report_revision': item['report_revision'],
            'frame_role': item['frame_role'],
            'event_type': item['event_type'],
            'source_timestamp': item['source_timestamp'],
            'captured_at_utc': item['captured_at_utc'],
            'expires_at_utc': item.get('expires_at_utc'),
            'content_sha256': item['content_sha256'],
            'byte_size': item['byte_size'],
            'stored_image': bool(item.get('stored_image')),
            'authorized': authorized,
            'authorization_detail': auth_detail,
            'image_url': f"/api/evidence/{item['evidence_id']}/image" if authorized else None,
        })
    return {
        'session': snap,
        'reports': reports_list,
        'events': events_list,
        'evidence': evidence_out,
    }


from pydantic import BaseModel, Field
from .monitor import Monitor, DEMO, SCENARIOS
from .exam_diagnostics import ExamDiagnosticRunner, SYNTHETIC_EXAM_FIXTURE

monitor = Monitor(ROOT)
exam_runner = ExamDiagnosticRunner(
    ROOT,
    busy_guard=lambda: bool(monitor.worker and monitor.worker.is_alive()),
    root_provider=lambda: ROOT,
)


class ExamStartRequest(BaseModel):
    recording_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    source: str | None = None
    device: Literal["mps", "cpu"] | None = None
    sample_fps: float = Field(default=2.0, ge=0.2, le=10.0)
    max_seconds: float | None = Field(default=None, gt=0, le=14400)


@app.get('/api/exam-diagnostics/options')
def exam_diagnostic_options():
    eligible = [row for row in recording_catalog().list() if row.get("can_diagnose_exam")]
    selection = ROOT / "configs/selected-model.json"
    version = json.loads(selection.read_text())["version"] if selection.exists() else None
    return {
        "fixture": SYNTHETIC_EXAM_FIXTURE,
        "eligible_recordings": eligible,
        "selected_model": version,
        "disclaimer": "Exam-hall multi-candidate diagnostic only; never emits lecture attendance/punctuality reports.",
    }


@app.post('/api/exam-diagnostics', status_code=202)
def start_exam_diagnostic(request: ExamStartRequest):
    try:
        if request.source and request.recording_id:
            raise HTTPException(422, "Choose one recording_id or synthetic fixture source.")
        source = request.recording_id or request.source or SYNTHETIC_EXAM_FIXTURE
        if source != SYNTHETIC_EXAM_FIXTURE and not re.fullmatch(r"[0-9a-f]{32}", source):
            raise HTTPException(422, "Choose an authorized exam recording ID or the synthetic exam fixture.")
        diag_id = exam_runner.start(
            source,
            device=request.device,
            sample_fps=request.sample_fps,
            max_seconds=request.max_seconds,
        )
        return {"diagnostic_id": diag_id}
    except RecordingError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get('/api/exam-diagnostics')
def exam_diagnostic_status():
    return exam_runner.status()


@app.post('/api/exam-diagnostics/{diagnostic_id}/stop')
def stop_exam_diagnostic(diagnostic_id: str):
    try:
        return exam_runner.stop(diagnostic_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown exam diagnostic run") from exc


@app.get('/api/exam-diagnostics/{diagnostic_id}/export')
def export_exam_diagnostic(diagnostic_id: str, format: Literal["json", "csv"] = "json"):
    import csv
    import io
    from fastapi.responses import PlainTextResponse

    run_data = exam_runner.get_run(diagnostic_id)
    if run_data is None:
        raise HTTPException(404, "Exam diagnostic run not found")
    if format == "json":
        return run_data
    timeline = run_data.get("full_timeline") or run_data.get("timeline") or []
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "diagnostic_id", "source_id", "source_mode", "relative_seconds",
        "source_pts_seconds", "frame_index", "candidate_count",
        "highest_confidence", "track_ids", "candidates_json",
    ])
    for item in timeline:
        writer.writerow([
            run_data.get("diagnostic_id"),
            run_data.get("source_id"),
            run_data.get("source_mode"),
            item.get("t"),
            item.get("source_pts_seconds"),
            item.get("frame_index"),
            item.get("candidate_count"),
            item.get("highest_confidence"),
            ";".join(item.get("track_ids") or []),
            json.dumps(item.get("candidates") or []),
        ])
    return PlainTextResponse(output.getvalue(), media_type="text/csv")


class StartRequest(BaseModel):
    recording_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    occurrence_id: str | None = None
    source: str | None = None
    model: str = ""
    device: Literal["mps","cpu"] | None = None
    profile: str | None = None
    timetable_slot: int | None = Field(default=None, ge=0)
    approved: bool = False
    duration: float = Field(default=3300, gt=0, le=86400)
    room: str = Field(default="Unassigned room", max_length=120)


@app.get('/api/monitor/options')
def monitor_options():
    eligible = [row for row in recording_catalog().list() if row["can_analyze"]]
    _, models = monitor.choices()
    selection = ROOT / "configs/selected-model.json"
    version = json.loads(selection.read_text())["version"] if selection.exists() else None
    return dict(script=DEMO, scripts=SCENARIOS, recordings=[r["id"] for r in eligible],
                eligible_recordings=eligible, selected_model=version, models=sorted(models))


@app.post('/api/monitor',status_code=202)
def start_monitor(request: StartRequest):
    try:
        if request.source and request.recording_id:
            raise HTTPException(422, "Choose one source or recording_id.")
        source = request.recording_id or request.source
        if not source or (source not in SCENARIOS and not re.fullmatch("[0-9a-f]{32}", source)):
            raise HTTPException(422, "Choose a catalog recording ID or a scripted scenario.")
        options = request.model_dump(exclude={"recording_id", "occurrence_id", "timetable_slot", "profile"})
        options["source"] = source
        assignment = None
        if request.occurrence_id:
            if request.timetable_slot is not None:
                raise ValueError("Choose an occurrence by its ID only.")
            assignment = get_occurrence(ROOT, request.occurrence_id)
        elif request.timetable_slot is not None:
            if source not in SCENARIOS:
                raise ValueError("Recorded analysis requires a stable occurrence_id.")
            entries = timetable_rows(ROOT)
            if request.timetable_slot >= len(entries):
                raise ValueError("Refresh the timetable and select an existing lecture.")
            assignment = entries[request.timetable_slot]
        if assignment:
            options["room"] = assignment["room"]
            if assignment.get("source") and source != assignment["source"]:
                raise ValueError("Select the recording assigned to this occurrence.")
            selected_mode = "synthetic_demo" if source in SCENARIOS else "recorded_neural"
            if assignment.get("monitoring_mode", "recorded_neural") != selected_mode:
                raise ValueError("Source and scheduled monitoring mode differ.")
            options["duration"] = scheduled_duration(assignment)
        if exam_runner.worker and exam_runner.worker.is_alive():
            raise RuntimeError("Exam diagnostic worker is running; wait or stop it before starting lecture analysis.")
        if webcam_manager.active:
            raise RuntimeError("Webcam detection worker is running; stop it before starting lecture analysis.")
        if request.profile:
            options["profile_id"] = request.profile
        session_id = monitor.start(**options, assignment=assignment)
        return dict(session_id=session_id)
    except RuntimeError as exc:
        raise HTTPException(409,str(exc)) from exc
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(422,str(exc)) from exc


@app.get('/api/monitor')
def monitor_status():
    return monitor.status()


@app.post('/api/monitor/{identifier}/stop')
def stop_monitor(identifier: str):
    try:
        return monitor.stop(identifier)
    except KeyError as exc:
        raise HTTPException(404,'Unknown session') from exc


class TimetableEntry(BaseModel):
    date: CalendarDate | None = None
    timezone: str | None = Field(default=None, max_length=100)
    period: str | None = Field(default=None, min_length=1, max_length=100)
    capture_offset_seconds: float | None = Field(default=None, allow_inf_nan=False)
    room: str = Field(min_length=1,max_length=120)
    teacher: str = Field(min_length=1,max_length=120)
    start: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    end: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    lecture_id: str | None = Field(default=None,min_length=1,max_length=120)
    classroom_id: str | None = Field(default=None,min_length=1,max_length=120)
    subject: str = Field(default="Unspecified subject",min_length=1,max_length=160)
    source: str | None = Field(default=None,max_length=240)
    camera_id: str | None = Field(default=None,max_length=120)
    monitoring_mode: Literal["recorded_neural","synthetic_demo"] = "recorded_neural"


@app.put('/api/timetable')
def save_timetable(entries: list[TimetableEntry]):
    if len(entries)>500 or any(e.end<=e.start for e in entries):
        raise HTTPException(422,'Use at most 500 same-day lectures with end after start')
    rows=[]
    ids=set()
    for entry in entries:
        row=entry.model_dump(mode="json", exclude_none=True)
        row["lecture_id"]=row.get("lecture_id") or str(uuid.uuid4())
        row["classroom_id"]=row.get("classroom_id") or row["room"]
        if row["lecture_id"] in ids:
            raise HTTPException(422,'Each timetable lecture_id must be unique')
        ids.add(row["lecture_id"])
        rows.append(row)
    try:
        windows = []
        for row in rows:
            if any(k in row for k in ("date", "timezone", "period", "capture_offset_seconds")):
                if not all(row.get(k) for k in ("date", "timezone", "period", "source")):
                    raise ValueError("Dated occurrences require date, timezone, period and source.")
                start, end = bounds(row)
                if row["monitoring_mode"] == "recorded_neural" and row.get("capture_offset_seconds") is None:
                    raise ValueError("Enter the clip start offset relative to the scheduled start.")
            else:
                start, end = row["start"], row["end"]
            for other, a, b in windows:
                if (other["classroom_id"] == row["classroom_id"]
                        and bool(row.get("date")) == bool(other.get("date"))
                        and start < b and a < end):
                    raise ValueError("Timetable entries overlap in the same classroom.")
            windows.append((row, start, end))
        save_rows(ROOT, rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return timetable()


@app.get('/api/monitor/{identifier}/reports')
def monitor_reports(identifier: str):
    return {'reports': ledger.current(identifier)}


@app.get('/api/monitor/{identifier}/events')
def monitor_events(identifier: str):
    return ledger.events(identifier)


@app.get('/api/monitor/{identifier}/detections')
def monitor_detections(
    identifier: str,
    t: float | None = None,
    tolerance: float = 0.75,
    start: float = 0.0,
    end: float | None = None,
    limit: int = 200,
):
    from .detection_store import DetectionStore
    active = monitor.active
    if not ((active and active.id == identifier) or ledger.get_session(identifier) is not None):
        raise HTTPException(404, 'Unknown session')
    store = DetectionStore(ledger.path.parent / 'detections.sqlite3')
    if t is not None:
        return {
            'session_id': identifier,
            'target_seconds': t,
            'tolerance': tolerance,
            'total_indexed': store.count(identifier),
            'frame': store.query_nearest(identifier, t, tolerance=tolerance),
        }
    return {
        'session_id': identifier,
        'start': start,
        'end': end,
        'total_indexed': store.count(identifier),
        'frames': store.query_window(identifier, start=start, end=end, limit=limit),
    }


@app.post('/api/monitor/{identifier}/export-annotated-mp4')
def export_annotated_mp4(identifier: str):
    from .annotator import FrameAnnotationState, annotate_video_from_states
    from .calibration import CameraCalibration
    from .detection_store import DetectionStore

    sess = ledger.get_session(identifier)
    if sess is None:
        raise HTTPException(404, 'Unknown session')
    source_id = sess.get('source_id')
    if not source_id:
        raise HTTPException(409, 'Session has no recorded source')
    store = DetectionStore(ledger.path.parent / 'detections.sqlite3')
    frames = store.query_window(identifier, start=0.0, end=None, limit=20000)
    if not frames:
        raise HTTPException(409, 'No indexed detections available for this session')

    cal_path = ROOT / 'configs' / 'calibration.json'
    geom = CameraCalibration.from_file(cal_path) if cal_path.exists() else None
    dur = float(sess.get('duration_seconds') or (frames[-1].get('source_video_seconds') or 30.0))
    states = [
        FrameAnnotationState(
            timestamp=float(f.get('source_video_seconds') or 0.0),
            raw_present=str(f.get('raw_teacher_present') or f.get('teacher_present') or 'N/A'),
            highest_confidence=f.get('highest_box_confidence'),
            confidence_color=str(f.get('confidence_color') or 'N/A'),
            camera_health=str(f.get('camera_health') or 'healthy'),
            role_confirmed=bool(f.get('role_confirmed')),
            confirmed_track_id=f.get('confirmed_track_id'),
            start_status=str((sess.get('summary') or {}).get('start_status') or 'Recorded'),
            presence_ratio=float((sess.get('summary') or {}).get('presence_ratio') or 0.0),
            criterion=str((sess.get('summary') or {}).get('criterion') or 'PROVISIONAL'),
            detections=list(f.get('detections') or []),
            duration=dur,
            sampled=True,
        )
        for f in frames
    ]
    out_path = ROOT / 'private-data' / 'evidence' / identifier / 'annotated.mp4'
    out_path.parent.mkdir(parents=True, exist_ok=True)
    catalog = RecordingCatalog(ROOT, ledger.path.parent)
    try:
        with catalog.analysis(source_id) as src:
            src.check_access()
            info = annotate_video_from_states(
                Path(src.decoder_path), out_path, states,
                geometry=geom, title=f"ClassPulse | {sess.get('room') or identifier}",
            )
    except RecordingError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {
        'session_id': identifier,
        'url': f'/api/monitor/{identifier}/annotated-mp4',
        **info,
    }


@app.get('/api/monitor/{identifier}/annotated-mp4')
def get_annotated_mp4(identifier: str):
    out_path = ROOT / 'private-data' / 'evidence' / identifier / 'annotated.mp4'
    if not out_path.exists():
        raise HTTPException(404, 'Annotated MP4 not exported yet for this session')
    return FileResponse(out_path, media_type='video/mp4', filename=f'{identifier}_annotated.mp4')


class WebcamStartRequest(BaseModel):
    device: Literal['mps', 'cpu'] = 'mps'
    camera_label: str | None = Field(default=None, max_length=120)


@app.post('/api/webcam/start')
def webcam_start(request: WebcamStartRequest):
    if (monitor.worker and monitor.worker.is_alive()) or (exam_runner.worker and exam_runner.worker.is_alive()):
        raise HTTPException(409, 'Another analysis worker is running; stop it before starting webcam detection.')
    try:
        return webcam_manager.start(device=request.device, camera_label=request.camera_label)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, f'Webcam model initialization failed: {exc}') from exc


@app.post('/api/webcam/stop')
def webcam_stop():
    return webcam_manager.stop()


@app.get('/api/webcam/status')
def webcam_status():
    return webcam_manager.status()


@app.post('/api/webcam/frame')
async def webcam_frame(
    file: UploadFile = File(...),
    client_ts: float | None = Form(default=None),
    seq: int | None = Form(default=None),
):
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(413, 'Webcam frame exceeds 2 MB limit.')
    try:
        return webcam_manager.process_jpeg_bytes(raw, client_ts=client_ts, seq=seq)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, f'Webcam inference error: {exc}') from exc


@app.get('/guide')
def guide_page():
    return FileResponse(ROOT / 'web' / 'guide.html')


@app.get('/api/guide')
def guide_playback(scenario: str = DEMO):
    from .guide import playback
    if scenario not in SCENARIOS:
        raise HTTPException(404, "Unknown scripted scenario")
    return playback(scenario)

# Recording bytes and catalog remain private. Discovery never decodes media.
from .recordings import RecordingCatalog, RecordingError, EXTENSIONS, UploadCoordinator
from .recording_video import fingerprint
from starlette.responses import JSONResponse, Response, StreamingResponse
from fastapi import Depends, UploadFile, File, Request
import shutil
import sqlite3
import tempfile

MAX_RECORDING_BYTES = int(os.environ.get('CLASSPULSE_UPLOAD_MAX_BYTES', str(2 * 1024**3)))
MIN_FREE_BYTES = int(os.environ.get('CLASSPULSE_UPLOAD_MIN_FREE_BYTES', str(10 * 1024**3)))
MAX_CONCURRENT_UPLOADS = int(os.environ.get('CLASSPULSE_MAX_CONCURRENT_UPLOADS', '2'))
UPLOAD_COORDINATOR = UploadCoordinator()

def recording_catalog():
    return RecordingCatalog(ROOT, ledger.path.parent)

@app.get('/api/recordings')
def list_recordings():
    return {'recordings': recording_catalog().list()}

@app.post('/api/recordings/rescan')
def rescan_recordings():
    catalog = recording_catalog()
    return {'discovered': catalog.scan(), 'recordings': catalog.list()}

@app.post('/api/recordings/generate-blank')
def generate_blank_recording():
    return {'recording': recording_catalog().generate_blank()}

@app.get('/api/recordings/{recording_id}')
def recording_details(recording_id: str):
    item = recording_catalog().get(recording_id)
    if not item:
        raise HTTPException(404, 'Recording not found')
    return item

@app.exception_handler(RecordingError)
async def recording_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers={"Cache-Control": "no-store"})


@app.post('/api/recordings/{recording_id}/validate')
def validate_recording(recording_id: str, request: Request):
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin != str(request.base_url).rstrip("/")):
        raise HTTPException(403, "Validate recordings from the local dashboard.")
    item = recording_catalog().validate(recording_id)
    if item["processing_status"] != "validated":
        raise HTTPException(422, item["validation"])
    return item


def open_recording_media(recording_id: str):
    # The request-scoped dependency closes the pinned file on completion or disconnect.
    with recording_catalog().media(recording_id) as media:
        yield media


def recording_range(value, size):
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", value, re.IGNORECASE)
    if match and any(match.groups()):
        first, last = match.groups()
        try:
            if first:
                start = int(first)
                end = min(int(last), size - 1) if last else size - 1
            else:
                start, end = max(0, size - int(last)), size - 1
            if 0 <= start <= end < size:
                return start, end
        except ValueError:
            pass
    raise HTTPException(416, "Request one satisfiable byte range.",
                        headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes",
                                 "Cache-Control": "no-store"})


@app.api_route('/api/recordings/{recording_id}/media', methods=["GET", "HEAD"])
def recording_media(request: Request, media=Depends(open_recording_media)):
    stream, result = media
    size = result["fingerprint"][2]
    etag = '"' + result["checksum"] + '"'
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store", "ETag": etag,
               "Cross-Origin-Resource-Policy": "same-origin", "X-Content-Type-Options": "nosniff"}
    start, end, status = 0, size - 1, 200
    if "range" in request.headers and request.headers.get("if-range", etag) == etag:
        start, end = recording_range(",".join(request.headers.getlist("range")), size)
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        status = 206
    headers["Content-Length"] = str(end - start + 1)
    if request.method == "HEAD":
        return Response(status_code=status, headers=headers, media_type=result["media_type"])

    def chunks():
        offset = start
        while offset <= end:
            chunk = os.pread(stream.fileno(), min(64 * 1024, end - offset + 1), offset)
            if not chunk or fingerprint(stream) != result["fingerprint"]:
                raise OSError("Recording changed during playback.")
            yield chunk
            offset += len(chunk)

    return StreamingResponse(chunks(), status_code=status, headers=headers, media_type=result["media_type"])


@app.post('/api/recordings/upload')
async def upload_recording(request: Request, file: UploadFile = File(...)):
    if not _is_allowed_upload_origin(request):
        raise HTTPException(403, 'Upload origin is not permitted')
    name = file.filename or ''
    if not name or name != Path(name).name or '\\' in name or any(ord(c) < 32 for c in name):
        raise HTTPException(422, 'Provide a filename without directory components')
    suffix = Path(name).suffix.lower()
    if suffix not in EXTENSIONS:
        raise HTTPException(422, 'Supported extensions: MP4, MOV, AVI and MKV')
    catalog = recording_catalog()
    catalog.uploads.mkdir(parents=True, exist_ok=True)
    if catalog.uploads.is_symlink() or not catalog.uploads.resolve().is_relative_to(ROOT.resolve()):
        raise HTTPException(400, 'Upload storage path is unsafe')
    expected_bytes = 0
    try:
        expected_bytes = max(0, int(request.headers.get('content-length', '0')))
    except ValueError:
        expected_bytes = 0
    token = UPLOAD_COORDINATOR.begin(
        catalog.uploads,
        min(expected_bytes, MAX_RECORDING_BYTES),
        MIN_FREE_BYTES,
        max_concurrent=MAX_CONCURRENT_UPLOADS,
    )
    tmp = None
    try:
        digest = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(dir=catalog.uploads, prefix='.partial-', delete=False) as out:
            tmp = Path(out.name)
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_RECORDING_BYTES:
                    raise HTTPException(413, 'Upload exceeds configured size limit')
                UPLOAD_COORDINATOR.ensure_additional(token, catalog.uploads, size, MIN_FREE_BYTES)
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, 'The selected file is empty')
        checksum = digest.hexdigest()
        with catalog.connect() as db:
            old = db.execute('SELECT * FROM recordings WHERE checksum=? AND source=?', (checksum, 'uploaded')).fetchone()
            if old:
                return {'recording': catalog.get(old['id']), 'duplicate': True}
        target = catalog.uploads / (uuid.uuid4().hex + suffix)
        tmp.replace(target)
        tmp = target
        try:
            item, duplicate = catalog.add(target, 'uploaded', checksum)
        except sqlite3.IntegrityError:
            with catalog.connect() as db:
                old = db.execute('SELECT * FROM recordings WHERE checksum=? AND source=?', (checksum, 'uploaded')).fetchone()
            if old:
                target.unlink(missing_ok=True)
                tmp = None
                return {'recording': catalog.get(old['id']), 'duplicate': True}
            raise
        if duplicate:
            target.unlink(missing_ok=True)
            tmp = None
            return {'recording': catalog.get(item['id']), 'duplicate': True}
        # The original user-facing name is metadata, never a filesystem path.
        with catalog.connect() as db:
            db.execute('UPDATE recordings SET name=? WHERE id=?', (name, item['id']))
        tmp = None
        return {'recording': catalog.get(item['id']), 'duplicate': duplicate}
    finally:
        UPLOAD_COORDINATOR.release(token)
        await file.close()
        if tmp is not None:
            tmp.unlink(missing_ok=True)
