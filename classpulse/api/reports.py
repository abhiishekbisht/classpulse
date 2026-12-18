"""Exception reports, human review, lecture history, consolidated exports, and notifications."""
from __future__ import annotations

from datetime import datetime
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..auth import AuthContext, record_audit, require_admin
from ..canonical_reports import DEFAULT_POLICY_SNAPSHOT, evaluate_class_start, evaluate_early_end

from ..exception_reports import ExceptionReportRepository
from ..lecture_history import LectureHistoryRepository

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


def _format_class_start(r: dict) -> dict:
    payload = r.get("payload") or {}
    ev = r.get("evidence") or {}
    sched = str(r.get("scheduled_start_at") or "")
    date_tag = sched[:10].replace("-", "") if len(sched) >= 10 else "00000000"
    delay_sec = ev.get("delay_seconds") if ev.get("delay_seconds") is not None else payload.get("delay_seconds")
    late_min = round(float(delay_sec) / 60.0, 1) if delay_sec is not None else None
    is_unattended = r.get("violation_code") == "unattended_lecture"
    rep_id = f"CSR-{date_tag}-{r.get('room_code', 'ROOM')}-{str(r['id'])[:4]}"
    s_dt = _parse_dt(r.get("scheduled_start_at"))
    e_dt = _parse_dt(r.get("scheduled_end_at"))
    g_dt = _parse_dt(r.get("confirmed_at") or r.get("updated_at") or r.get("created_at")) or s_dt
    timeline = payload.get("timeline") or []
    canonical = None
    if s_dt and e_dt and g_dt and isinstance(timeline, list) and timeline:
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
        "date": sched[:10] if len(sched) >= 10 else None,
        "timezone": payload.get("timezone") or "UTC",
        "scheduled_start": r.get("scheduled_start_at"),
        "scheduled_end": r.get("scheduled_end_at"),
        "actual_start": "Not attended" if is_unattended and not r.get("return_at") else r.get("observed_at"),
        "late_minutes": None if is_unattended else late_min,
        "status": (canonical["status"] if canonical else None) or payload.get("status") or ("Not attended" if is_unattended else "Late start"),
        "lifecycle": (canonical["lifecycle"] if canonical else None) or ("FINALIZED" if r.get("confirmed_at") else "PROVISIONAL"),
        "policy_snapshot": (canonical["policy_snapshot"] if canonical else None) or payload.get("policy_snapshot") or DEFAULT_POLICY_SNAPSHOT,
        "arrival_delay_seconds": canonical["actual_arrival_delay_s"] if canonical else delay_sec,
        "delay_beyond_grace_seconds": canonical["delay_beyond_grace_s"] if canonical else None,
        "window_durations": canonical["window_durations"] if canonical else None,
        "canonical_timeline": canonical["timeline"] if canonical else timeline,
        "confirmed_at": r.get("confirmed_at"),
        "generated_at": r.get("confirmed_at") or r.get("updated_at") or r.get("created_at"),
        "evidence": ev_items,
        "evidence_frame_url": _safe_same_origin_url(ev.get("evidence_frame_url")),
        "review_status": r.get("review_status"),
        "lecture_occurrence_id": r.get("lecture_occurrence_id"),
        "model_provenance": payload.get("model_provenance") or {"pipeline": "hybrid_g3", "note": "Role inferred from video; identity unverified."},
    }


def _format_early_end(r: dict) -> dict:
    payload = r.get("payload") or {}
    ev = r.get("evidence") or {}
    sched = str(r.get("scheduled_end_at") or "")
    date_tag = sched[:10].replace("-", "") if len(sched) >= 10 else "00000000"
    rep_id = f"EER-{date_tag}-{r.get('room_code', 'ROOM')}-{str(r['id'])[:4]}"
    s_dt = _parse_dt(r.get("scheduled_start_at"))
    e_dt = _parse_dt(r.get("scheduled_end_at"))
    g_dt = _parse_dt(r.get("confirmed_at") or r.get("updated_at") or r.get("created_at")) or e_dt
    timeline = payload.get("timeline") or []
    canonical = None
    if s_dt and e_dt and g_dt and isinstance(timeline, list) and timeline:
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
        "date": str(r.get("scheduled_start_at") or sched)[:10] or None,
        "timezone": payload.get("timezone") or "UTC",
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
        "durations": canonical["durations"] if canonical else None,
        "canonical_timeline": canonical["timeline"] if canonical else timeline,
        "confirmed_at": r.get("confirmed_at"),
        "generated_at": r.get("confirmed_at") or r.get("updated_at") or r.get("created_at"),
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
    if not row:
        raise HTTPException(404, "Class Start Report not found")
    return _format_class_start(row)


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
    if not row:
        raise HTTPException(404, "Early End Report not found")
    return _format_early_end(row)


@router.get("/api/reports/{report_type}/{report_id}/export")
def export_typed_report(report_type: str, report_id: str, format: str = "pdf"):
    if report_type not in {"class-start", "early-end"}:
        raise HTTPException(404, "Unsupported report type")
    try:
        row = ExceptionReportRepository().get_report(report_id)
        if not row:
            raise HTTPException(404, "Report not found")
        formatted = _format_class_start(row) if report_type == "class-start" else _format_early_end(row)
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
