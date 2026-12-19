"""Exception reports, human review, lecture history, consolidated exports, and notifications."""
from __future__ import annotations

from datetime import datetime
import json
import re
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..auth import AuthContext, record_audit, require_admin
from ..canonical_reports import DEFAULT_POLICY_SNAPSHOT, evaluate_class_start, evaluate_early_end
from ..core.config import ROOT
from ..exception_reports import ExceptionReportRepository
from ..lecture_history import LectureHistoryRepository
from ..presence import interval_totals, official_seconds
from ..report_completion import artifact_verified, output_folder
from ..repositories import StudioRepository

router = APIRouter(dependencies=[Depends(require_admin)])


class ExceptionReviewRequest(BaseModel):
    review_status: str = Field(pattern="^(pending_review|confirmed|dismissed)$")
    review_note: str = ""


@router.get("/api/exception-reports")
def list_exception_reports(violation_code: str | None = None, review_status: str | None = None):
    return {
        "reports": ExceptionReportRepository().list_reports(
            violation_code=violation_code or None,
            review_status=review_status or None,
        )
    }


@router.get("/api/exception-reports/{report_id}")
def get_exception_report(report_id: str):
    rep = ExceptionReportRepository().get_report(report_id)
    if not rep:
        raise HTTPException(404, "Exception report not found")
    return rep


@router.post("/api/exception-reports/{report_id}/review")
def review_exception_report(
    report_id: str,
    request: ExceptionReviewRequest,
    auth: AuthContext = Depends(require_admin),
):
    try:
        updated = ExceptionReportRepository().review_report(
            report_id, request.review_status, request.review_note
        )
        record_audit(
            "report_reviewed",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="exception_report",
            resource_id=report_id,
            detail={"review_status": request.review_status},
        )
        return updated
    except KeyError as exc:
        raise HTTPException(404, "Exception report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/exception-reports/{report_id}/download.{extension}")
def download_exception_report(report_id: str, extension: str):
    try:
        payload, media_type, filename = ExceptionReportRepository().export_report(report_id, extension)
    except KeyError as exc:
        raise HTTPException(404, "Exception report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/lecture-history")
def list_lecture_history(
    date: str | None = None,
    classroom_id: str | None = None,
    faculty: str | None = None,
    status: str | None = None,
):
    try:
        return {
            "lectures": LectureHistoryRepository().list_history(
                date_str=date or None,
                classroom_id=classroom_id or None,
                faculty=faculty or None,
                status=status or None,
            )
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/lecture-history/consolidated.{extension}")
def download_consolidated_history(
    extension: str,
    date: str | None = None,
    classroom_id: str | None = None,
    faculty: str | None = None,
    status: str | None = None,
):
    try:
        payload, media_type, filename = LectureHistoryRepository().export_consolidated(
            extension,
            date_str=date or None,
            classroom_id=classroom_id or None,
            faculty=faculty or None,
            status=status or None,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/notifications")
def list_notifications():
    return {"notifications": LectureHistoryRepository().list_notifications()}


def _safe_same_origin_url(url: str | None) -> str | None:
    if not url or not isinstance(url, str):
        return None
    u = url.strip()
    if u.startswith("/api/") or u.startswith("/static/"):
        return u
    return None


def _normalize_evidence_items(ev: dict, payload: dict) -> list[dict]:
    items = []
    raw_list = ev.get("frames") or payload.get("evidence_frames") or []
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            items.append({
                "label": str(item.get("label") or "Evidence frame"),
                "time": item.get("time") or item.get("source_timestamp"),
                "url": _safe_same_origin_url(item.get("url") or item.get("evidence_frame_url")),
                "teacher_confidence": item.get("teacher_confidence", item.get("confidence")),
                "person_confidence": item.get("person_confidence"),
                "box": item.get("box"),
                "track_id": item.get("track_id"),
                "presence_state": item.get("presence_state"),
                "provenance": item.get("provenance") or "pipeline_capture",
            })
    single_url = _safe_same_origin_url(ev.get("evidence_frame_url"))
    if not items and single_url:
        items.append({
            "label": str(ev.get("label") or "Captured evidence"),
            "time": ev.get("observed_at") or payload.get("observed_at"),
            "url": single_url,
            "teacher_confidence": ev.get("teacher_confidence"),
            "person_confidence": ev.get("person_confidence"),
            "box": ev.get("box"),
            "track_id": ev.get("track_id"),
            "presence_state": ev.get("presence_state"),
            "provenance": "pipeline_capture",
        })
    return items


def _parse_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
    except ValueError:
        return None


def _report_clock(payload: dict) -> ZoneInfo:
    try:
        return ZoneInfo(payload.get("timezone") or "UTC")
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        return ZoneInfo("UTC")


def _report_date(timestamp: datetime | None, clock: ZoneInfo) -> str | None:
    if timestamp is None:
        return None
    return timestamp.astimezone(clock).date().isoformat()


def _attach_capture(report: dict, row: dict) -> dict:
    """Attach only validated frames close to the actual scheduled event."""
    session_id = report.get("session_id")
    if not session_id:
        return report
    try:
        sid = UUID(session_id)
        snapshot = StudioRepository().analysis_snapshot(str(sid)) or {}
        context = snapshot.get("lecture_context") or {}
        if (context.get("occurrence_id") != row.get("lecture_occurrence_id") or not snapshot.get("report_ready")
                or snapshot.get("lifecycle") != "COMPLETED"):
            return report
        folder = output_folder(ROOT, snapshot["session_id"])
        if not artifact_verified(folder, "report.json", snapshot):
            return report
        source = json.loads((folder / "report.json").read_text())
    except (OSError, ValueError, KeyError, TypeError):
        return report
    if UUID(source["session_id"]) != sid:
        return report
    canonical = (row.get("payload") or {}).get("canonical_evaluation") or {}
    policy = report.get("policy_snapshot") or DEFAULT_POLICY_SNAPSHOT
    scheduled_start = _parse_dt(report.get("scheduled_start"))
    scheduled_end = _parse_dt(report.get("scheduled_end"))
    if scheduled_start is None or scheduled_end is None:
        return report
    offset = float(snapshot.get("schedule_offset_seconds", context.get("recording_offset_seconds", 0.)))
    if report["report_type"] == "class_start":
        milestones = {
            "Scheduled start": 0.,
            "Arrival grace expiry": policy["arrival_grace_seconds"],
            "Observed arrival": canonical.get("estimated_arrival_s"),
            "Arrival confirmed": canonical.get("arrival_confirmed_s"),
            "Arrival window expiry": policy["arrival_window_seconds"],
        }
    else:
        milestones = {
            "Last supported presence": canonical.get("last_confirmed_presence_s"),
            "Observed departure": canonical.get("final_departure_s") or canonical.get("suspected_departure_s"),
            "Observed return": canonical.get("last_return_s"),
            "Scheduled end": (scheduled_end - scheduled_start).total_seconds(),
        }
    observed_until = _parse_dt(report.get("generated_at"))
    if observed_until is None:
        return report
    evidence = []
    for label, event in milestones.items():
        if event is None or event > (observed_until - scheduled_start).total_seconds():
            continue
        candidates = [frame for frame in source.get("evidence", [])
                      if abs(frame["source_timestamp"] + offset - event) <= 2.]
        if not candidates:
            continue
        frame = min(candidates, key=lambda item: abs(item["source_timestamp"] + offset - event))
        name = frame["path"]
        if not re.fullmatch(r"evidence-\d{2}\.jpg", name) or not artifact_verified(folder, name, snapshot):
            continue
        observation = frame.get("observation") or {}
        evidence.append(dict(
            label=label, time=frame["source_timestamp"], event_offset_seconds=event,
            url=f"/api/monitor/{sid}/evidence/{name}", teacher_confidence=observation.get("teacher_confidence"),
            person_confidence=observation.get("person_confidence"), box=(observation.get("display") or {}).get("box"),
            track_id=observation.get("track_id"), presence_state=observation.get("state"),
            session_id=str(sid), classroom_id=context.get("classroom_id"), provenance="validated_pipeline_capture",
        ))
    return dict(report, evidence=evidence or report["evidence"])


def _presence_fields(canonical: dict | None) -> dict:
    if canonical is None:
        return {}
    totals = interval_totals(canonical["timeline"])
    return {
        "scheduled_duration_seconds": canonical.get("scheduled_duration_s"),
        "presence_seconds": official_seconds(totals),
        "direct_presence_seconds": totals["present"],
        "inferred_presence_seconds": totals["inferred"],
        "absence_seconds": totals["absent"],
        "uncertain_seconds": totals["unknown"],
        "missing_footage_seconds": totals["no_data"],
    }


def _format_class_start(r: dict) -> dict:
    payload = r.get("payload") or {}
    ev = r.get("evidence") or {}
    clock = _report_clock(payload)
    s_dt = _parse_dt(r.get("scheduled_start_at"))
    e_dt = _parse_dt(r.get("scheduled_end_at"))
    date = _report_date(s_dt, clock)
    date_tag = date.replace("-", "") if date else "00000000"
    delay_sec = ev.get("delay_seconds") if ev.get("delay_seconds") is not None else payload.get("delay_seconds")
    late_min = round(float(delay_sec) / 60.0, 1) if delay_sec is not None else None
    is_unattended = r.get("violation_code") == "unattended_lecture"
    rep_id = f"CSR-{date_tag}-{r.get('room_code', 'ROOM')}-{str(r['id'])[:4]}"
    g_dt = _parse_dt(r.get("confirmed_at") or r.get("updated_at") or r.get("created_at")) or s_dt
    timeline = payload.get("timeline") or []
    canonical = payload.get("canonical_evaluation")
    if canonical is None and s_dt and e_dt and g_dt and isinstance(timeline, list) and timeline:
        canonical = evaluate_class_start(
            report_id=rep_id,
            scheduled_start=s_dt,
            scheduled_end=e_dt,
            generated_at=g_dt,
            timeline=timeline,
            policy=payload.get("policy_snapshot"),
            estimated_arrival_s=float(delay_sec) if delay_sec is not None else None,
        )
    ev_items = _normalize_evidence_items(ev, payload)
    return {
        "id": r["id"],
        "report_id": rep_id,
        "report_type": "class_start",
        "session_id": payload.get("session_id"),
        "schedule_id": payload.get("schedule_id"),
        "classroom": r.get("room_code"),
        "room_code": r.get("room_code"),
        "camera": payload.get("camera_label"),
        "subject": r.get("subject"),
        "period": r.get("subject"),
        "scheduled_teacher": r.get("assigned_faculty"),
        "faculty_name": r.get("assigned_faculty"),
        "identity_verification_status": "UNVERIFIED_ROLE_INFERENCE_ONLY",
        "date": date,
        "timezone": clock.key,
        "scheduled_start": r.get("scheduled_start_at"),
        "scheduled_end": r.get("scheduled_end_at"),
        "actual_start": canonical["estimated_arrival_at"] if canonical else
                        ("Not attended" if is_unattended and not r.get("return_at") else r.get("observed_at")),
        "late_minutes": None if is_unattended else late_min,
        "status": (canonical["status"] if canonical else None) or payload.get("status") or ("Not attended" if is_unattended else "Late start"),
        "lifecycle": (canonical["lifecycle"] if canonical else None) or ("FINALIZED" if r.get("confirmed_at") else "PROVISIONAL"),
        "policy_snapshot": (canonical["policy_snapshot"] if canonical else None) or payload.get("policy_snapshot") or DEFAULT_POLICY_SNAPSHOT,
        "arrival_delay_seconds": canonical["actual_arrival_delay_s"] if canonical else delay_sec,
        "delay_beyond_grace_seconds": canonical["delay_beyond_grace_s"] if canonical else None,
        "window_durations": canonical["window_durations"] if canonical else None,
        "canonical_timeline": canonical["timeline"] if canonical else timeline,
        **_presence_fields(canonical),
        "confirmed_at": r.get("confirmed_at"),
        "generated_at": canonical["generated_at"] if canonical else r.get("updated_at") or r.get("created_at"),
        "superseded_status": payload.get("superseded_status"),
        "evidence": ev_items,
        "evidence_frame_url": _safe_same_origin_url(ev.get("evidence_frame_url")),
        "review_status": r.get("review_status"),
        "lecture_occurrence_id": r.get("lecture_occurrence_id"),
        "model_provenance": payload.get("model_provenance") or {"pipeline": "hybrid_g3", "note": "Role inferred from video; identity unverified."},
    }


def _format_early_end(r: dict) -> dict:
    payload = r.get("payload") or {}
    ev = r.get("evidence") or {}
    clock = _report_clock(payload)
    s_dt = _parse_dt(r.get("scheduled_start_at"))
    e_dt = _parse_dt(r.get("scheduled_end_at"))
    end_date = _report_date(e_dt, clock)
    date_tag = end_date.replace("-", "") if end_date else "00000000"
    rep_id = f"EER-{date_tag}-{r.get('room_code', 'ROOM')}-{str(r['id'])[:4]}"
    g_dt = _parse_dt(r.get("confirmed_at") or r.get("updated_at") or r.get("created_at")) or e_dt
    timeline = payload.get("timeline") or []
    canonical = payload.get("canonical_evaluation")
    if canonical is None and s_dt and e_dt and g_dt and isinstance(timeline, list) and timeline:
        canonical = evaluate_early_end(
            report_id=rep_id,
            scheduled_start=s_dt,
            scheduled_end=e_dt,
            generated_at=g_dt,
            timeline=timeline,
            policy=payload.get("policy_snapshot"),
        )
    ev_items = _normalize_evidence_items(ev, payload)
    returned_at = r.get("return_at")
    final_early_min = (
        round(canonical["final_early_departure_s"] / 60.0, 1)
        if canonical is not None
        else (0.0 if returned_at else payload.get("minutes_early"))
    )
    return {
        "id": r["id"],
        "report_id": rep_id,
        "report_type": "early_end",
        "session_id": payload.get("session_id"),
        "schedule_id": payload.get("schedule_id"),
        "classroom": r.get("room_code"),
        "room_code": r.get("room_code"),
        "camera": payload.get("camera_label"),
        "subject": r.get("subject"),
        "period": r.get("subject"),
        "scheduled_teacher": r.get("assigned_faculty"),
        "faculty_name": r.get("assigned_faculty"),
        "identity_verification_status": "UNVERIFIED_ROLE_INFERENCE_ONLY",
        "date": _report_date(s_dt, clock) or end_date,
        "timezone": clock.key,
        "scheduled_start": r.get("scheduled_start_at"),
        "scheduled_end": r.get("scheduled_end_at"),
        "departure_at": r.get("observed_at"),
        "left_early_minutes": final_early_min,
        "returned_at": returned_at,
        "ended_early": (canonical["final_early_departure_s"] > 0) if canonical is not None else (returned_at is None),
        "status": (canonical["status"] if canonical else None) or payload.get("status") or ("Ended early" if returned_at is None else "Returned before end"),
        "lifecycle": (canonical["lifecycle"] if canonical else None) or ("FINALIZED" if r.get("confirmed_at") else "PROVISIONAL"),
        "policy_snapshot": (canonical["policy_snapshot"] if canonical else None) or payload.get("policy_snapshot") or DEFAULT_POLICY_SNAPSHOT,
        "temporary_absences": canonical["temporary_absences"] if canonical else [],
        "temporary_absence_seconds": canonical["temporary_absence_seconds"] if canonical else 0.0,
        "final_early_departure_seconds": canonical["final_early_departure_s"] if canonical else None,
        "durations": canonical["durations"] if canonical else None,
        "canonical_timeline": canonical["timeline"] if canonical else timeline,
        **_presence_fields(canonical),
        "confirmed_at": r.get("confirmed_at"),
        "generated_at": canonical["generated_at"] if canonical else r.get("updated_at") or r.get("created_at"),
        "evidence": ev_items,
        "evidence_frame_url": _safe_same_origin_url(ev.get("evidence_frame_url")),
        "review_status": r.get("review_status"),
        "lecture_occurrence_id": r.get("lecture_occurrence_id"),
        "model_provenance": payload.get("model_provenance") or {"pipeline": "hybrid_g3", "note": "Role inferred from video; identity unverified."},
    }


def _filter_formatted(items: list[dict], date: str | None, classroom: str | None, faculty: str | None) -> list[dict]:
    out = items
    if date:
        out = [x for x in out if str(x.get("scheduled_start") or x.get("scheduled_end") or "").startswith(date)]
    if classroom:
        c = classroom.strip().lower()
        out = [x for x in out if c in str(x.get("room_code") or "").lower()]
    if faculty:
        f = faculty.strip().lower()
        out = [x for x in out if f in str(x.get("faculty_name") or "").lower()]
    return out


@router.get("/api/reports/class-start")
def list_class_start_reports(date: str | None = None, classroom: str | None = None, faculty: str | None = None):
    rows = ExceptionReportRepository().list_reports()
    items = [_format_class_start(r) for r in rows if r.get("report_type") == "Class Start Report" or r.get("violation_code") in {"late_start", "unattended_lecture"}]
    return {"reports": _filter_formatted(items, date, classroom, faculty)}


@router.get("/api/reports/class-start/{report_id}")
def get_class_start_report(report_id: str):
    try:
        row = ExceptionReportRepository().get_report(report_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not row or (row["report_type"] != "Class Start Report" and row["violation_code"] not in {"late_start", "unattended_lecture"}):
        raise HTTPException(404, "Class Start Report not found")
    return _attach_capture(_format_class_start(row), row)


@router.get("/api/reports/early-end")
def list_early_end_reports(date: str | None = None, classroom: str | None = None, faculty: str | None = None):
    rows = ExceptionReportRepository().list_reports()
    items = [_format_early_end(r) for r in rows if r.get("report_type") == "Early End Report" or r.get("violation_code") == "early_departure"]
    return {"reports": _filter_formatted(items, date, classroom, faculty)}


@router.get("/api/reports/early-end/{report_id}")
def get_early_end_report(report_id: str):
    try:
        row = ExceptionReportRepository().get_report(report_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not row or row["report_type"] != "Early End Report":
        raise HTTPException(404, "Early End Report not found")
    return _attach_capture(_format_early_end(row), row)


@router.get("/api/reports/{report_type}/{report_id}/export")
def export_typed_report(report_type: str, report_id: str, format: str = "pdf"):
    if report_type not in {"class-start", "early-end"}:
        raise HTTPException(404, "Unsupported report type")
    try:
        row = ExceptionReportRepository().get_report(report_id)
        expected_type = "Class Start Report" if report_type == "class-start" else "Early End Report"
        if not row or (row["report_type"] != expected_type and not (report_type == "class-start" and row["violation_code"] in {"late_start", "unattended_lecture"})):
            raise HTTPException(404, "Report not found")
        formatted = _format_class_start(row) if report_type == "class-start" else _format_early_end(row)
        formatted = _attach_capture(formatted, row)
        ext = format.lower().strip()
        if ext == "json":
            return Response(
                content=json.dumps(formatted, indent=2).encode("utf-8"),
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{formatted["report_id"]}.json"'},
            )
        payload, media_type, filename = ExceptionReportRepository().export_report(report_id, format, formatted=formatted)
    except HTTPException:
        raise
    except KeyError as exc:
        raise HTTPException(404, "Report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
