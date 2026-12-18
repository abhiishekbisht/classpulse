"""Technical video reports built exclusively from persisted session observations."""
from __future__ import annotations

import base64
import csv
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NotRequired, TYPE_CHECKING, TypedDict
from collections.abc import Sequence
from xml.sax.saxutils import escape
from .repositories import StudioRepository
from .presence import (CanonicalObservation, ObservationRow, PresenceInterval, PresenceTotals,
                       PresenceRevision, SampledPresenceLedger, State, SUPPORTED, interval_totals,
                       observation_state, official_seconds, project_intervals, project_observation)


if TYPE_CHECKING:
    from .progressive import PreviewChannel


class DetectionSummary(TypedDict):
    analyzed_frames: int
    valid_observations: int
    person_counts: list[int]
    supported_role_observations: int
    uncertain_observations: int
    observed_role_seconds: float
    confirmed_present_seconds: float
    inferred_seconds: float
    absent_seconds: float
    unknown_seconds: float
    no_data_seconds: float
    coverage_ratio: float
    role_duration_bounds_seconds: list[float]


class RecordingMetadata(TypedDict):
    filename: str
    duration: float | None
    width: int | None
    height: int | None
    source_fps: float | None


class EvidenceFrame(TypedDict):
    path: str
    source_timestamp: float
    detections: list[dict[str, Any]]
    observation: CanonicalObservation | None


class AnalysisReport(TypedDict):
    session_id: str
    generated_at: str
    recording: RecordingMetadata
    recording_id: NotRequired[str | None]
    source_mode: NotRequired[str]
    model_profile: NotRequired[str]
    lecture_context: dict[str, Any] | None
    lecture_punctuality: dict[str, Any] | None
    detection_summary: DetectionSummary
    timeline: list[PresenceInterval]
    duration_seconds: float
    presence_totals: PresenceTotals
    presence_policy: str
    interval_revisions: list[PresenceRevision]
    model: dict[str, Any]
    performance: dict[str, Any]
    accuracy: str
    limitations: list[str]
    observations: list[ObservationRow]
    observations_truncated: bool
    evidence: list[EvidenceFrame]
    source_metadata: NotRequired[dict[str, Any]]
    evaluation_identity: NotRequired[dict[str, Any]]


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.tmp-", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp_path, target)


def observation_timeline(rows: Sequence[ObservationRow], duration: float, step: float) -> list[PresenceInterval]:
    """Compatibility projection for sessions written before the presence ledger."""
    ledger = SampledPresenceLedger(step)
    for row in sorted(rows, key=lambda r: r.get("elapsed", r.get("source_video_seconds")) or 0.0):
        stamp = row.get("elapsed", row.get("source_video_seconds"))
        if stamp is not None and 0 <= stamp < duration:
            ledger.observe(stamp, observation_state(row))
    return [PresenceInterval(start=row["start"], end=row["end"],
                             state={"present": "model_supported_role", "unknown": "uncertain"}.get(row["state"], row["state"]))
            for row in ledger.snapshot(duration)]


def make_timeline_drawing(timeline: Sequence[PresenceInterval], duration: float, *, width: float, height: float):
    from reportlab.graphics.shapes import Drawing, Rect
    from reportlab.lib.colors import HexColor

    colors = {
        "present": "#15803D", "inferred": "#0369A1", "absent": "#BE123C",
        "unknown": "#B45309", "no_data": "#CBD5E1",
    }
    chart = Drawing(width, height)
    # Projection also coalesces adjacent intervals that have the same state.
    for segment in project_intervals(timeline, duration):
        start = width * segment["start"] / duration
        end = width * segment["end"] / duration
        rect = Rect(start, 0, end - start, height)
        rect.fillColor = HexColor(colors[segment["state"]])
        rect.strokeWidth = 0
        rect.strokeOpacity = 0
        chart.add(rect)
    return chart


def generate_report(
    root: Path, identifier: str, channel: PreviewChannel | None = None, *,
    destination: Path | None = None,
) -> AnalysisReport:
    repo = StudioRepository()
    snapshot = repo.analysis_snapshot(identifier)
    if not snapshot:
        raise ValueError('Analysis session not found')
    recording = repo.get_recording(snapshot['source_id']) if snapshot.get('source_id') else None
    total = repo.observation_count(identifier)
    duration = float(snapshot.get('duration',0))
    configuration = snapshot.get('performance', {}).get('configuration') or {}
    step = configuration.get('effective_observation_period') or 1 / float(configuration.get('sampling_fps', 5))
    folder = destination if destination is not None else Path(root) / "private-data/outputs" / identifier
    folder.mkdir(parents=True,exist_ok=True)
    csv_path=folder/'observations.csv'
    rows_for_json: list[ObservationRow] = []
    persisted = snapshot.get("presence_ledger")
    timeline = project_intervals(persisted["intervals"], duration) if persisted is not None else None
    legacy_ledger = SampledPresenceLedger(step) if timeline is None else None
    supported = 0
    uncertain = 0
    valid_observations = 0
    person_counts = []
    csv_tmp = folder / f".observations.csv.tmp-{os.getpid()}"
    with csv_tmp.open('w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=[
            "seq", "source_video_seconds", "elapsed", "confidence", "candidate_count", "role_confirmed",
            "observation_state", "sample_state", "camera_health", "observation", "detections",
        ])
        writer.writeheader()
        for batch in repo.iter_observations(identifier, batch_size=5000):
            for raw in batch:
                row = project_observation(raw, timeline)
                stamp = row.get("elapsed", row.get("source_video_seconds"))
                state = State(row["observation_state"])
                if legacy_ledger and stamp is not None and 0 <= stamp < duration:
                    legacy_ledger.observe(stamp, state)
                writer.writerow({key: json.dumps(row[key]) if key in {"observation", "detections"} and key in row
                                 else row.get(key) for key in writer.fieldnames})
                if len(rows_for_json) < 20000:
                    rows_for_json.append(row)
                    person_counts.append(len(row.get("detections") or []))
                supported += int(state in SUPPORTED)
                uncertain += int(state == State.UNKNOWN)
                valid_observations += int(state != State.NO_DATA)
    os.replace(csv_tmp, csv_path)
    if legacy_ledger is not None:
        timeline = legacy_ledger.snapshot(duration)
    if timeline is None:
        raise ValueError("Analysis timeline is unavailable")
    totals = interval_totals(timeline)
    observed_seconds = official_seconds(totals)
    uncertain_seconds = totals["unknown"]
    recording_meta: RecordingMetadata = (
        RecordingMetadata(filename=recording.original_filename, duration=recording.duration_seconds,
             width=recording.width, height=recording.height, source_fps=recording.source_fps)
        if recording else
        RecordingMetadata(
            filename=(snapshot.get('sanitized_url') or 'Live RTSP stream (not recorded)')
            if snapshot.get('source_mode') == 'live_feed'
            else 'Live webcam (not recorded)',
            duration=duration,
            width=snapshot.get('frame_width'),
            height=snapshot.get('frame_height'),
            source_fps=None,
        )
    )
    lecture_punctuality = None
    if isinstance(snapshot.get("lecture_context"), dict) and snapshot["lecture_context"].get("occurrence_id"):
        from .punctuality import LecturePunctualityEngine
        lecture_punctuality = LecturePunctualityEngine().get_occurrence_status(snapshot["lecture_context"]["occurrence_id"])
        if lecture_punctuality is None:
            raise ValueError("Linked lecture occurrence is unavailable")
    report = AnalysisReport(session_id=identifier,generated_at=datetime.now(timezone.utc).isoformat(),
        recording=recording_meta,
        lecture_context=snapshot.get('lecture_context'),
        lecture_punctuality=lecture_punctuality,
        detection_summary=DetectionSummary(analyzed_frames=total,valid_observations=valid_observations,
            person_counts=person_counts,supported_role_observations=supported,
            uncertain_observations=uncertain, observed_role_seconds=observed_seconds,
            confirmed_present_seconds=totals["present"], inferred_seconds=totals["inferred"],
            absent_seconds=totals["absent"], unknown_seconds=uncertain_seconds,
            no_data_seconds=totals["no_data"],
            coverage_ratio=(duration - totals["no_data"]) / duration if duration else 0,
            role_duration_bounds_seconds=[observed_seconds, min(duration, observed_seconds+uncertain_seconds+totals["no_data"])]),
        timeline=timeline, duration_seconds=duration, presence_totals=totals,
        presence_policy="Direct and validated physical tracking intervals count once. Unknown and No Data are excluded.",
        interval_revisions=(persisted or {}).get("revisions", []),
        model=dict(version=snapshot.get('model_version'),sha256=snapshot.get('model_sha256'),
            configuration=snapshot.get('performance',{}).get('configuration'),actual_device=snapshot.get('performance',{}).get('actual_device'),tracker=snapshot.get('tracker','anonymous temporal tracker')),
        performance=snapshot.get('performance',{}),accuracy='Not independently evaluated',
        limitations=['Model role support is not a human-reviewed teacher identity.',
            'Scheduled statuses require a linked lecture occurrence.',
            'Unknown observations are not confirmed absence.','Accuracy: Not independently evaluated.'],observations=rows_for_json,
        observations_truncated=(total > len(rows_for_json)), evidence=[])
    # Direct legacy generation remains available for historical tools and fixtures.
    # Production completion supplies a staging directory and a registered identity.
    if destination is not None:
        identity = repo.analysis_identity(identifier)
        if identity is None:
            raise ValueError("Analysis identity is unavailable")
        report["model_profile"] = identity.model_profile
        report["recording_id"] = identity.recording_id
        report["source_mode"] = snapshot.get("source_mode", "recorded_neural")
    if "source_metadata" in snapshot:
        report["source_metadata"] = snapshot["source_metadata"]
    if "evaluation_identity" in snapshot:
        report["evaluation_identity"] = snapshot["evaluation_identity"]
    evidence = report["evidence"]
    if channel:
        frames = [*channel.evidence, *getattr(channel, "evidence_landmarks", {}).values(),
                  *getattr(channel, "evidence_transitions", ())]
        ordered = sorted({frame["source_timestamp"]: frame for frame in frames}.values(),
                         key=lambda frame: frame["source_timestamp"])
        for i, frame in enumerate(ordered):
            name=f'evidence-{i:02}.jpg'
            _atomic_write_bytes(folder/name, base64.b64decode(frame['jpeg'].split(',',1)[1]))
            observed = frame.get("observation")
            if observed:
                observed = project_observation(dict(elapsed=observed["elapsed_seconds"],
                                                    observation=observed, observation_state=observed["state"],
                                                    camera_health=observed["camera_health"]), timeline)["observation"]
            evidence.append(EvidenceFrame(path=name,source_timestamp=frame['source_timestamp'],detections=frame['detections'],
                                 observation=observed))
        report['performance']['preview_encoding_ms']=channel.render_seconds*1000/max(1,channel.count)
    json_path=folder/'report.json'
    _atomic_write_bytes(json_path, json.dumps(report,indent=2).encode('utf-8'))
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("CPTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=colors.HexColor("#181A1F"), spaceAfter=4)
    sub_style = ParagraphStyle("CPSub", parent=styles["BodyText"], fontName="Helvetica", fontSize=9, textColor=colors.HexColor("#5B636E"), spaceAfter=10)
    h2_style = ParagraphStyle("CPH2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=colors.HexColor("#181A1F"), spaceBefore=10, spaceAfter=6)
    body_style = ParagraphStyle("CPBody", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.5, textColor=colors.HexColor("#1F2329"), leading=13)

    story = []
    story.append(Paragraph("ClassPulse — Session Analysis &amp; Presence Report", title_style))
    story.append(Paragraph(f"Session: {escape(identifier)} &nbsp;|&nbsp; Generated: {escape(report['generated_at'][:19].replace('T', ' '))} UTC", sub_style))

    ds = report["detection_summary"]
    rec = report["recording"]
    perf = report["performance"]
    mod = report["model"]
    obs_s = float(ds.get("observed_role_seconds") or 0.0)
    dur_s = duration
    pct = (obs_s / dur_s * 100.0) if dur_s > 0 else 0.0
    cov_pct = ds["coverage_ratio"] * 100

    summary_rows = [
        ["Metric", "Value", "Metric", "Value"],
        ["Source", str(rec.get("filename") or "—")[:38], "Resolution", f"{rec.get('width') or '?'} x {rec.get('height') or '?'}"],
        ["Duration", f"{dur_s:.1f}s", "Supported Presence", f"{obs_s:.1f}s ({pct:.1f}%)"],
        ["Valid Samples", f"{ds.get('valid_observations', 0)} / {ds.get('analyzed_frames', 0)}", "Monitoring Coverage", f"{cov_pct:.1f}%"],
        ["Direct Presence", f"{totals['present']:.1f}s", "Tracking Supported", f"{totals['inferred']:.1f}s"],
        ["Confirmed Absence", f"{totals['absent']:.1f}s", "Uncertain", f"{totals['unknown']:.1f}s"],
        ["No Data", f"{totals['no_data']:.1f}s", "Valid Teacher Samples", str(supported)],
        ["Device", str(mod.get("actual_device") or "—"), "Inference Speed", f"{perf.get('inference_fps', '—')} FPS"],
    ]
    if isinstance(lecture_punctuality, dict):
        summary_rows.append(["Start Status", str(lecture_punctuality.get("canonical_start_status") or lecture_punctuality.get("start_status") or "—"),
                             "75% Criterion", str(lecture_punctuality.get("criterion_75_status") or "—")])
        late = lecture_punctuality.get("minutes_late")
        early = lecture_punctuality.get("minutes_early")
        summary_rows.append(["End Status", str(lecture_punctuality.get("canonical_end_status") or lecture_punctuality.get("end_status") or "—"),
                             "Minutes Late", str(late) if late is not None else "—"])
        summary_rows.append(["Minutes Early", str(early) if early is not None else "—",
                             "Scheduled Presence", f"{lecture_punctuality['present_seconds']:.1f}s"])

    tbl = Table(summary_rows, colWidths=[34 * mm, 52 * mm, 36 * mm, 52 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#181A1F")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#F7F8FA")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 1), (2, -1), "Helvetica-Bold"),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 8))

    if timeline and dur_s > 0:
        story.append(Paragraph("Presence Timeline", h2_style))
        story.append(make_timeline_drawing(timeline, dur_s, width=174 * mm, height=6 * mm))
        story.append(Paragraph("Green: Direct presence  |  Blue: Tracking support  |  Red: Absence  |  Amber: Uncertain  |  Slate: No Data", sub_style))

    story.append(Paragraph("Model &amp; Limitations", h2_style))
    story.append(Paragraph(f"Model: {escape(str(mod.get('version') or 'Hybrid G / V2'))} (SHA-256: {escape(str(mod.get('sha256') or '—')[:12])}) &nbsp;|&nbsp; Tracker: {escape(str(mod.get('tracker') or 'anonymous'))}", body_style))
    for limitation in report["limitations"]:
        story.append(Paragraph(f"• {escape(str(limitation))}", body_style))

    if evidence:
        story.append(Paragraph("Representative Evidence Frames", h2_style))
        for item in evidence[:6]:
            dets_txt = f"{len(item.get('detections') or [])} detections"
            story.append(Paragraph(f"Source timestamp: {item['source_timestamp']:.2f}s ({dets_txt})", sub_style))
            image = Image(str(folder / item["path"]), width=165 * mm, height=95 * mm, kind="proportional")
            story.append(image)
            story.append(Spacer(1, 6))

    pdf_path = folder / "report.pdf"
    pdf_tmp = folder / f".report.pdf.tmp-{os.getpid()}"
    SimpleDocTemplate(str(pdf_tmp), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm).build(story)
    os.replace(pdf_tmp, pdf_path)
    if destination is None:
        for kind, path in (("report_json", json_path), ("observations_csv", csv_path), ("report_pdf", pdf_path)):
            repo.add_output(identifier, kind, path)
    return report
