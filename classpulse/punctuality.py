"""Automatic lecture start, presence/departure intelligence, and scheduled classroom feed monitor."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any, Callable, TypedDict
from urllib.parse import quote, urlparse, urlunparse
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .calibration import CameraCalibration
from .canonical_reports import CanonicalReportInputs, evaluate_class_start, evaluate_early_end
from .core.config import load_classpulse_config
from .database import get_engine
from .exception_reports import ExceptionReportRepository
from .models import AnalysisSession, Classroom, LectureEvent, LectureOccurrence
from .pipeline_errors import log_failure, persist
from .policy import Policy
from .presence import VERSION, State, SUPPORTED, append_interval, interval_totals, official_seconds, project_intervals

ROOT = Path(__file__).resolve().parents[1]


def _uuid(val: str | uuid.UUID) -> uuid.UUID:
    return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))


def resolve_stream_credentials(stream_url: str, cred_ref: str | None, root: Path = ROOT) -> str:
    """Resolve local camera credentials from env or private-data/runtime/camera_credentials.json without storing secrets in DB."""
    if "***@" not in (stream_url or ""):
        return stream_url
    if not cred_ref:
        raise PermissionError("Camera stream requires a local camera_credential_ref.")
    user = pwd = None
    env_val = os.environ.get(f"CLASSPULSE_CAM_CRED_{cred_ref.strip().upper()}")
    if env_val and ":" in env_val:
        user, pwd = env_val.split(":", 1)
    else:
        cred_file = root / "private-data/runtime/camera_credentials.json"
        if cred_file.is_file():
            data = json.loads(cred_file.read_text(encoding="utf-8"))
            entry = data.get(cred_ref.strip())
            if isinstance(entry, dict):
                user = entry.get("username")
                pwd = entry.get("password")
    if not user or pwd is None:
        raise PermissionError(f"Local credentials not found for camera_credential_ref '{cred_ref}'.")
    parsed = urlparse(stream_url)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = f":{parsed.port}" if parsed.port else ""
    netloc = f"{quote(str(user), safe='')}:{quote(str(pwd), safe='')}@{host}{port}"
    return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, ""))


def _event_dict(ev: LectureEvent) -> dict[str, Any]:
    return {
        "id": str(ev.id),
        "event_type": ev.event_type,
        "event_key": ev.event_key,
        "event_at": ev.event_at.isoformat(),
        "confirmed_at": ev.confirmed_at.isoformat() if ev.confirmed_at else None,
        "delay_seconds": ev.delay_seconds,
        "detail": ev.detail,
    }


def _occurrence_status_dict(occ: LectureOccurrence, room_code: str | None, events: list[LectureEvent]) -> dict[str, Any]:
    early_seconds = None
    early_event = next((event for event in events if event.event_type == "early_end"), None)
    if occ.early_end_status == "ended_early" and early_event is not None:
        early_seconds = max(0., (occ.scheduled_end_at - early_event.event_at).total_seconds())
    elif occ.early_end_status in {"ended_on_time", "returned_before_end"}:
        early_seconds = 0.
    return {
        "occurrence_id": str(occ.id),
        "classroom_id": str(occ.classroom_id),
        "room_code": room_code,
        "subject": occ.subject,
        "assigned_faculty": occ.assigned_faculty,
        "faculty_role_note": "Timetable metadata only; unreviewed observations are provisional.",
        "provisional_review_required": occ.provisional_review_required,
        "occurrence_date": occ.occurrence_date.isoformat(),
        "timezone": occ.timezone,
        "scheduled_start_at": occ.scheduled_start_at.isoformat(),
        "scheduled_end_at": occ.scheduled_end_at.isoformat(),
        "lecture_status": occ.lecture_status,
        "first_observed_at": occ.first_observed_at.isoformat() if occ.first_observed_at else None,
        "role_confirmed_at": occ.role_confirmed_at.isoformat() if occ.role_confirmed_at else None,
        "subsequent_arrival_at": occ.subsequent_arrival_at.isoformat() if occ.subsequent_arrival_at else None,
        "final_departure_at": occ.final_departure_at.isoformat() if occ.final_departure_at else None,
        "delay_seconds": occ.delay_seconds,
        "minutes_late": round(max(0., occ.delay_seconds) / 60, 2) if occ.delay_seconds is not None else None,
        "minutes_early": round(early_seconds / 60, 2) if early_seconds is not None else None,
        "present_seconds": round(float(occ.present_seconds or 0.0), 2),
        "absent_seconds": round(float(occ.absent_seconds or 0.0), 2),
        "uncertain_seconds": round(float(occ.uncertain_seconds or 0.0), 2),
        "no_data_seconds": round(float(occ.no_data_seconds or 0.0), 2),
        "presence_ratio": occ.presence_ratio,
        "presence_ratio_upper": occ.presence_ratio_upper,
        "criterion_75_status": occ.criterion_75_status,
        "early_end_status": occ.early_end_status,
        "start_status": (occ.status_summary or {}).get("start_status", occ.lecture_status),
        "end_status": occ.early_end_status,
        "canonical_start_status": (occ.status_summary or {}).get("class_start_status"),
        "canonical_end_status": (occ.status_summary or {}).get("canonical_end_status"),
        "inferred_seconds": (occ.status_summary or {}).get("inferred_seconds", 0.0),
        "status_summary": occ.status_summary or {},
        "events": [_event_dict(e) for e in events],
    }


class ExceptionReportContext(TypedDict):
    occurrence_id: uuid.UUID
    classroom_id: uuid.UUID | None
    room_code: str
    subject: str
    assigned_faculty: str
    scheduled_start_at: datetime
    scheduled_end_at: datetime
    presence_ratio: float | None
    presence_ratio_upper: float | None


class LecturePunctualityEngine:
    """Evaluates lecture start, departure/return, early-end, and 75% presence rules with idempotent events."""

    def __init__(self, policy: Policy | None = None) -> None:
        cfg = load_classpulse_config()
        punctuality = cfg["punctuality"]
        self.policy = policy or Policy(
            grace=punctuality["on_time_grace_min"] * 60,
            attendance_deadline=punctuality["not_attended_after_min"] * 60,
            end_grace=punctuality["early_end_cutoff_min"] * 60,
            minimum_ratio=punctuality["presence_criterion"],
        )
        self.report_policy = {
            "arrival_grace_seconds": self.policy.grace,
            "arrival_window_seconds": self.policy.attendance_deadline,
            "arrival_confirmation_seconds": cfg["presence"]["arrival_confirm_sec"],
            "early_end_cutoff_seconds": self.policy.end_grace,
            "departure_confirmation_seconds": cfg["presence"]["departure_confirm_sec"],
            "presence_criterion": self.policy.minimum_ratio,
        }
        self.engine = get_engine()

    @staticmethod
    def _emit_event_idempotent(
        db: Session,
        occ_id: uuid.UUID,
        session_id: uuid.UUID | None,
        event_type: str,
        event_at: datetime,
        *,
        event_key: str | None = None,
        confirmed_at: datetime | None = None,
        delay_seconds: float | None = None,
        detail: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> None:
        stmt = (
            pg_insert(LectureEvent)
            .values(
                id=uuid.uuid4(),
                lecture_occurrence_id=occ_id,
                analysis_session_id=session_id,
                event_type=event_type,
                event_key=event_key or event_type,
                event_at=event_at,
                confirmed_at=confirmed_at,
                delay_seconds=delay_seconds,
                detail=detail,
                metadata_json=metadata_json,
            )
            .on_conflict_do_nothing(constraint="uq_lecture_events_occ_key")
        )
        db.execute(stmt)

    @staticmethod
    def _point_in_zones(detections: list[dict[str, Any]], calibration: CameraCalibration | None, fw: int | None, fh: int | None) -> tuple[bool, bool]:
        if not detections:
            return False, False
        if calibration is None or not fw or not fh:
            return True, False
        in_teaching = False
        in_doorway = False
        for det in detections:
            box = det.get("box_xyxy") or det.get("bbox")
            if not box or len(box) != 4:
                continue
            cx = min(1.0, max(0.0, ((float(box[0]) + float(box[2])) * 0.5) / float(fw)))
            cy = min(1.0, max(0.0, float(box[3]) / float(fh)))
            pt = (cx, cy)
            if calibration.teaching_zone and CameraCalibration.contains(calibration.teaching_zone, pt):
                in_teaching = True
            if calibration.entry_exit_doorway and CameraCalibration.contains(calibration.entry_exit_doorway, pt):
                in_doorway = True
        return (in_teaching or in_doorway), in_doorway

    @staticmethod
    def _append_interval(summary: dict[str, Any], start_sec: float, end_sec: float, state: str) -> None:
        intervals = summary.setdefault("intervals", [])
        if intervals:
            start_sec = max(start_sec, intervals[-1]["end"])
        append_interval(intervals, start_sec, end_sec, "unknown" if state == "uncertain" else state)

    def _update_ratios(self, occ: LectureOccurrence, now_ts: datetime, *, minimum_ratio: float | None = None) -> None:
        dur = max(1.0, (occ.scheduled_end_at - occ.scheduled_start_at).total_seconds())
        present = float(occ.present_seconds or 0.0)
        absent = float(occ.absent_seconds or 0.0)
        uncertain = float(occ.uncertain_seconds or 0.0)
        no_data = float(occ.no_data_seconds or 0.0)
        observed_total = min(dur, present + absent + uncertain + no_data)
        unobserved = max(0.0, dur - observed_total)
        ratio = min(1.0, present / dur)
        upper = min(1.0, (present + uncertain + no_data + unobserved) / dur)
        occ.presence_ratio = round(ratio, 4)
        occ.presence_ratio_upper = round(upper, 4)
        minimum = self.policy.minimum_ratio if minimum_ratio is None else minimum_ratio
        occ.criterion_75_status = "YES" if ratio >= minimum else ("NO" if upper < minimum else "PENDING / UNCERTAIN")

    def _sync_exception_reports(
        self,
        db: Session,
        occ: LectureOccurrence,
        room: Classroom | None,
        summary: dict[str, Any],
    ) -> None:
        room_code = room.room_code if room else "Unknown"
        common = ExceptionReportContext(
            occurrence_id=occ.id,
            classroom_id=occ.classroom_id,
            room_code=room_code,
            subject=occ.subject,
            assigned_faculty=occ.assigned_faculty,
            scheduled_start_at=occ.scheduled_start_at,
            scheduled_end_at=occ.scheduled_end_at,
            presence_ratio=occ.presence_ratio,
            presence_ratio_upper=occ.presence_ratio_upper,
        )
        if summary.get("canonical_evaluated_at"):
            self._sync_canonical_reports(db, occ, room, summary, common)
            self._sync_presence_exception(db, occ, summary, common)
            return
        if occ.lecture_status == "late_start":
            ExceptionReportRepository.upsert_with_session(
                db,
                **common,
                report_key="late_start",
                report_type="Class Start Report",
                violation_code="late_start",
                observed_at=occ.first_observed_at,
                confirmed_at=occ.role_confirmed_at,
                evidence_json={"delay_seconds": occ.delay_seconds, "healthy_frames": summary.get("healthy_frames", 0)},
                payload_json={"status": "Late start", "delay_seconds": occ.delay_seconds},
            )
        if occ.lecture_status in {"unattended_cutoff", "late_arrival_after_cutoff"}:
            ExceptionReportRepository.upsert_with_session(
                db,
                **common,
                report_key="unattended_lecture",
                report_type="Class Start Report",
                violation_code="unattended_lecture",
                observed_at=occ.scheduled_start_at + timedelta(seconds=self.policy.attendance_deadline),
                confirmed_at=occ.role_confirmed_at,
                return_at=occ.subsequent_arrival_at,
                evidence_json={"healthy_frames": summary.get("healthy_frames", 0), "subsequent_arrival_at": occ.subsequent_arrival_at.isoformat() if occ.subsequent_arrival_at else None},
                payload_json={"status": "Not attended within 15m" if occ.subsequent_arrival_at is None else "Not attended within 15m (subsequent arrival recorded)", "subsequent_arrival_at": occ.subsequent_arrival_at.isoformat() if occ.subsequent_arrival_at else None},
            )
        for dep in summary.get("departures", []):
            dep_at = datetime.fromisoformat(dep["at"])
            if (occ.scheduled_end_at - dep_at).total_seconds() > self.policy.end_grace:
                ret_at = datetime.fromisoformat(dep["return_at"]) if dep.get("return_at") else None
                idx = dep.get("index", 1)
                ExceptionReportRepository.upsert_with_session(
                    db,
                    **common,
                    report_key=f"early_departure:{idx}",
                    report_type="Early End Report",
                    violation_code="early_departure",
                    observed_at=dep_at,
                    confirmed_at=datetime.fromisoformat(dep["confirmed_at"]) if dep.get("confirmed_at") else dep_at,
                    return_at=ret_at,
                    evidence_json={"departure_index": idx, "doorway_seen_at": summary.get("doorway_seen_at"), "return_at": dep.get("return_at")},
                    payload_json={"status": "Ended early" if ret_at is None else "Early departure (returned)", "minutes_early": round((occ.scheduled_end_at - dep_at).total_seconds() / 60.0, 2)},
                )
        self._sync_presence_exception(db, occ, summary, common)

    def _sync_presence_exception(
        self, db: Session, occ: LectureOccurrence, summary: dict[str, Any], common: ExceptionReportContext,
    ) -> None:
        if occ.criterion_75_status == "NO" and summary.get("healthy_frames", 0) > 0:
            ExceptionReportRepository.upsert_with_session(
                db,
                **common,
                report_key="below_75_presence",
                report_type="Presence Summary Report",
                violation_code="below_75_presence",
                observed_at=occ.scheduled_end_at,
                confirmed_at=datetime.now(timezone.utc),
                evidence_json={"present_seconds": occ.present_seconds, "absent_seconds": occ.absent_seconds, "uncertain_seconds": occ.uncertain_seconds, "no_data_seconds": occ.no_data_seconds},
                payload_json={"status": "Presence below 75%", "presence_ratio": occ.presence_ratio, "presence_ratio_upper": occ.presence_ratio_upper},
            )

    def _sync_canonical_reports(
        self, db: Session, occ: LectureOccurrence, room: Classroom | None,
        summary: dict[str, Any], common: ExceptionReportContext,
    ) -> None:
        evaluated = datetime.fromisoformat(summary["canonical_evaluated_at"])
        session_id = summary.get("presence_session_id")
        sid = _uuid(session_id) if session_id else None
        source = db.get(AnalysisSession, sid) if sid else None
        def relative(value: datetime | None) -> float | None:
            return (value - occ.scheduled_start_at).total_seconds() if value is not None else None

        def stamp(seconds: float | None) -> datetime | None:
            return occ.scheduled_start_at + timedelta(seconds=seconds) if seconds is not None else None

        policy = summary.setdefault("policy_snapshot", dict(self.report_policy))
        inputs = CanonicalReportInputs(
            report_id=str(occ.id), scheduled_start=occ.scheduled_start_at,
            scheduled_end=occ.scheduled_end_at, generated_at=evaluated, timeline=summary["intervals"], policy=policy,
        )
        provenance = {
            "pipeline": source.model_profile if source else None,
            "model_version": (source.snapshot or {}).get("model_version") if source else None,
            "sha256": (source.snapshot or {}).get("model_sha256") if source else None,
        }
        prior_start = summary.get("class_start_status")
        start = evaluate_class_start(
            **inputs, estimated_arrival_s=relative(occ.first_observed_at),
            confirmed_role_s=relative(occ.role_confirmed_at), arrival_confirmed_s=relative(occ.role_confirmed_at),
            prior_status=summary.get("superseded_start_status") or prior_start,
        )
        end = evaluate_early_end(**inputs)
        if prior_start == "NOT_ATTENDED_WITHIN_WINDOW" and start["status"] == "VERY_LATE_ARRIVAL":
            summary["superseded_start_status"] = prior_start
        summary.update(class_start_status=start["status"], canonical_end_status=end["status"])
        occ.early_end_status = {
            "ENDED_EARLY_DID_NOT_RETURN": "ended_early",
            "RETURNED_BEFORE_END": "returned_before_end",
            "ENDED_ON_TIME": "ended_on_time",
            "PROVISIONAL_EARLY_DEPARTURE": "provisional_early_departure",
            "INCOMPLETE_MONITORING": "needs_review",
            "UNCERTAIN": "needs_review",
        }.get(end["status"], "in_progress")
        departures = summary.get("departures") or []
        final_departure = stamp(end["final_departure_s"])
        occ.final_departure_at = final_departure
        if end["status"] == "ENDED_EARLY_DID_NOT_RETURN" and final_departure is not None:
            self._emit_event_idempotent(db, occ.id, sid, "early_end", final_departure, confirmed_at=evaluated)

        def payload(result: dict[str, Any]) -> dict[str, Any]:
            return dict(canonical_evaluation=result, status=result["status"], lifecycle=result["lifecycle"],
                        session_id=session_id, schedule_id=str(occ.schedule_id) if occ.schedule_id else None,
                        timezone=occ.timezone, camera_label=room.camera_label if room else None,
                        policy_snapshot=policy, model_provenance=provenance)

        if start["status"] != "PENDING":
            data = payload(start)
            data.update(delay_seconds=start["actual_arrival_delay_s"],
                        superseded_status=summary.get("superseded_start_status"))
            violation = {
                "LATE_START": "late_start", "VERY_LATE_ARRIVAL": "late_start",
                "NOT_ATTENDED_WITHIN_WINDOW": "unattended_lecture",
            }.get(start["status"], "class_start_status")
            ExceptionReportRepository.upsert_with_session(
                db, **common, report_key="canonical_class_start",
                report_type="Class Start Report", violation_code=violation, payload_json=data,
                observed_at=stamp(start["estimated_arrival_s"]), confirmed_at=occ.role_confirmed_at,
                return_at=occ.subsequent_arrival_at,
            )
        if departures or end["temporary_absences"] or end["suspected_departure_s"] is not None:
            last_departure = departures[-1] if departures else {}
            observed = final_departure or stamp(end["suspected_departure_s"])
            if observed is None and last_departure.get("at"):
                observed = datetime.fromisoformat(last_departure["at"])
            ExceptionReportRepository.upsert_with_session(
                db, **common, report_key="canonical_early_end",
                report_type="Early End Report", violation_code="early_departure",
                payload_json=payload(end), observed_at=observed,
                confirmed_at=evaluated if final_departure is not None else None,
                return_at=stamp(end["last_return_s"]),
            )

    def record_observation(
        self,
        occurrence_id: str,
        *,
        observed_at: datetime,
        camera_health: str = "healthy",
        observation_state: str = "none",
        role_confirmed: bool = False,
        candidate_count: int = 0,
        detections: list[dict[str, Any]] | None = None,
        frame_width: int | None = None,
        frame_height: int | None = None,
        session_id: str | None = None,
        step_seconds: float | None = None,
    ) -> dict[str, Any]:
        oid = _uuid(occurrence_id)
        sid = _uuid(session_id) if session_id else None
        obs_ts = observed_at.astimezone(timezone.utc)

        with Session(self.engine) as db, db.begin():
            occ = db.get(LectureOccurrence, oid, with_for_update=True)
            if not occ:
                raise KeyError(occurrence_id)
            room = db.get(Classroom, occ.classroom_id)
            cal = CameraCalibration.from_dict(room.calibration_json) if (room and room.calibration_json) else None

            summary = dict(occ.status_summary or {})
            summary.setdefault("healthy_frames", 0)
            summary.setdefault("no_data_frames", 0)
            summary.setdefault("uncertain_frames", 0)
            summary.setdefault("teacher_present_state", "absent")
            summary.setdefault("departure_count", 0)
            summary.setdefault("return_count", 0)
            summary.setdefault("departures", [])
            summary.setdefault("intervals", [])
            summary.setdefault("provisional_note", "Assigned faculty is timetable metadata; role evidence is provisional.")

            last_iso = summary.get("last_obs_at")
            last_ts = datetime.fromisoformat(last_iso) if last_iso else occ.scheduled_start_at
            if last_iso and obs_ts <= last_ts:
                events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at)))
                return _occurrence_status_dict(occ, room.room_code if room else None, events)
            delta = max(0.0, (min(obs_ts, occ.scheduled_end_at) - max(last_ts, occ.scheduled_start_at)).total_seconds())
            dt = min(delta, max(0.0, float(step_seconds))) if step_seconds is not None else delta
            prev_obs_state = summary.get("last_obs_state")
            summary["last_obs_at"] = obs_ts.isoformat()

            if occ.lecture_status == "scheduled":
                occ.lecture_status = "awaiting_arrival"
                self._emit_event_idempotent(
                    db, oid, sid, "lecture_started", occ.scheduled_start_at,
                    detail=f"Scheduled monitoring active for {occ.subject} ({room.room_code if room else ''}).",
                )

            dur = max(1.0, (occ.scheduled_end_at - occ.scheduled_start_at).total_seconds())
            end_sec = max(0.0, min(dur, (obs_ts - occ.scheduled_start_at).total_seconds()))
            start_sec = max(0.0, end_sec - dt)
            elapsed_from_start = (obs_ts - occ.scheduled_start_at).total_seconds()
            zone_supported, in_doorway = self._point_in_zones(detections or [], cal, frame_width, frame_height)

            if camera_health == "no_data" or observation_state == "no_data":
                summary["no_data_frames"] += 1
                summary["last_obs_state"] = "no_data"
                occ.no_data_seconds = float(occ.no_data_seconds or 0.0) + dt
                self._append_interval(summary, start_sec, end_sec, "no_data")
                self._emit_event_idempotent(
                    db, oid, sid, "camera_no_data", obs_ts,
                    detail="Stream interruption or unreadable camera frame; not treated as departure or absence.",
                )
                if occ.lecture_status in {"scheduled", "awaiting_arrival"}:
                    occ.lecture_status = "no_data"
            else:
                summary["healthy_frames"] += 1
                explicit = State._value2member_map_.get(observation_state)
                has_candidate = (explicit != State.ABSENT and
                                 (candidate_count > 0 or observation_state in {"candidate_uncertain", "teacher_selected", "confirmed_teacher"}))
                is_confirmed = (explicit in SUPPORTED if explicit else
                                bool(role_confirmed) or observation_state in {"teacher_selected", "confirmed_teacher"})

                if (has_candidate and zone_supported) or is_confirmed:
                    if in_doorway:
                        summary["doorway_seen_at"] = obs_ts.isoformat()
                    summary["away_since_at"] = None

                    if occ.first_observed_at is None or obs_ts < occ.first_observed_at:
                        occ.first_observed_at = obs_ts
                    self._emit_event_idempotent(
                        db, oid, sid, "first_observation", occ.first_observed_at,
                        delay_seconds=max(0.0, (occ.first_observed_at - occ.scheduled_start_at).total_seconds()),
                        detail="First teaching-role candidate observed in calibrated zone.",
                    )

                    if is_confirmed:
                        if step_seconds is None and prev_obs_state == "absent":
                            occ.absent_seconds = float(occ.absent_seconds or 0.0) + dt
                            self._append_interval(summary, start_sec, end_sec, "absent")
                        else:
                            occ.present_seconds = float(occ.present_seconds or 0.0) + dt
                            self._append_interval(summary, start_sec, end_sec, "present")
                        summary["last_obs_state"] = "present"

                        if occ.role_confirmed_at is None:
                            occ.role_confirmed_at = obs_ts
                        self._emit_event_idempotent(
                            db, oid, sid, "role_confirmed", occ.role_confirmed_at,
                            confirmed_at=occ.role_confirmed_at,
                            delay_seconds=max(0.0, (occ.first_observed_at - occ.scheduled_start_at).total_seconds()),
                            detail="Temporal/spatial role evidence confirmed teaching-role candidate (provisional).",
                        )

                        # Handle return after confirmed departure
                        if summary["teacher_present_state"] == "away":
                            summary["return_count"] += 1
                            rc = summary["return_count"]
                            summary["teacher_present_state"] = "present"
                            occ.final_departure_at = None
                            if summary["departures"]:
                                summary["departures"][-1]["return_at"] = obs_ts.isoformat()
                            self._emit_event_idempotent(
                                db, oid, sid, "return", obs_ts,
                                event_key=f"return:{rc}",
                                confirmed_at=obs_ts,
                                detail=f"Teacher role returned to classroom (return #{rc}).",
                            )
                        else:
                            summary["teacher_present_state"] = "present"

                        arrival_ref = occ.first_observed_at or obs_ts
                        delay = max(0.0, (arrival_ref - occ.scheduled_start_at).total_seconds())
                        if occ.lecture_status == "unattended_cutoff":
                            if occ.subsequent_arrival_at is None:
                                occ.subsequent_arrival_at = arrival_ref
                            occ.lecture_status = "late_arrival_after_cutoff"
                            occ.delay_seconds = round(delay, 2)
                            self._emit_event_idempotent(
                                db, oid, sid, "subsequent_arrival", arrival_ref,
                                confirmed_at=occ.role_confirmed_at,
                                delay_seconds=round(delay, 2),
                                detail=f"Subsequent arrival observed {delay/60:.1f} min after scheduled start (unattended cutoff preserved).",
                            )
                        elif occ.lecture_status not in {"on_time", "late_start", "late_arrival_after_cutoff"}:
                            occ.delay_seconds = round(delay, 2)
                            if delay <= self.policy.grace:
                                occ.lecture_status = "on_time"
                                self._emit_event_idempotent(
                                    db, oid, sid, "on_time_start", arrival_ref,
                                    confirmed_at=occ.role_confirmed_at,
                                    delay_seconds=round(delay, 2),
                                    detail=f"Arrived within {int(self.policy.grace // 60)}-minute grace period.",
                                )
                            elif delay <= self.policy.attendance_deadline:
                                occ.lecture_status = "late_start"
                                self._emit_event_idempotent(
                                    db, oid, sid, "late_start", arrival_ref,
                                    confirmed_at=occ.role_confirmed_at,
                                    delay_seconds=round(delay, 2),
                                    detail=f"Late start: observed {delay/60:.1f} min after scheduled start.",
                                )
                            else:
                                cutoff_ts = occ.scheduled_start_at + timedelta(seconds=self.policy.attendance_deadline)
                                self._emit_event_idempotent(
                                    db, oid, sid, "unattended_cutoff", cutoff_ts,
                                    detail="15-minute unattended cutoff exceeded before confirmed arrival.",
                                )
                                occ.subsequent_arrival_at = arrival_ref
                                occ.lecture_status = "late_arrival_after_cutoff"
                                self._emit_event_idempotent(
                                    db, oid, sid, "subsequent_arrival", arrival_ref,
                                    confirmed_at=occ.role_confirmed_at,
                                    delay_seconds=round(delay, 2),
                                    detail=f"Subsequent arrival observed {delay/60:.1f} min after scheduled start.",
                                )
                    else:
                        summary["uncertain_frames"] += 1
                        summary["last_obs_state"] = "uncertain"
                        occ.uncertain_seconds = float(occ.uncertain_seconds or 0.0) + dt
                        self._append_interval(summary, start_sec, end_sec, "uncertain")
                        self._emit_event_idempotent(
                            db, oid, sid, "uncertain_role", obs_ts,
                            detail="Candidate observed without sufficient temporal/spatial confirmation.",
                        )
                elif has_candidate or explicit == State.UNKNOWN:
                    summary["uncertain_frames"] += 1
                    summary["last_obs_state"] = "uncertain"
                    occ.uncertain_seconds = float(occ.uncertain_seconds or 0.0) + dt
                    self._append_interval(summary, start_sec, end_sec, "uncertain")
                else:
                    # No candidate detected on healthy camera frame
                    if summary["teacher_present_state"] == "present":
                        away_iso = summary.get("away_since_at")
                        away_ts = datetime.fromisoformat(away_iso) if away_iso else obs_ts
                        if away_iso is None:
                            summary["away_since_at"] = obs_ts.isoformat()
                        away_elapsed = (obs_ts - away_ts).total_seconds()
                        door_iso = summary.get("doorway_seen_at")
                        door_recent = door_iso is not None and (away_ts - datetime.fromisoformat(door_iso)).total_seconds() <= 15.0
                        confirm_gap = 3.0 if door_recent else 10.0
                        if step_seconds is None and prev_obs_state == "present":
                            occ.present_seconds = float(occ.present_seconds or 0.0) + dt
                            self._append_interval(summary, start_sec, end_sec, "present")
                            summary["last_obs_state"] = "absent"
                        elif away_elapsed >= confirm_gap:
                            summary["departure_count"] += 1
                            dc = summary["departure_count"]
                            summary["teacher_present_state"] = "away"
                            summary["away_since_at"] = None
                            summary["last_obs_state"] = "absent"
                            occ.final_departure_at = away_ts
                            summary["departures"].append({"index": dc, "at": away_ts.isoformat(),
                                                          "confirmed_at": obs_ts.isoformat(), "return_at": None})
                            self._emit_event_idempotent(
                                db, oid, sid, "departure", away_ts,
                                event_key=f"departure:{dc}",
                                confirmed_at=obs_ts,
                                detail=f"Confirmed departure #{dc} ({'doorway-supported' if door_recent else 'sustained healthy absence'}).",
                            )
                            # Reclassify the confirmation-gap waiting period from uncertain to confirmed absence
                            reclassified = min(float(occ.uncertain_seconds or 0.0), max(0.0, away_elapsed - dt))
                            occ.uncertain_seconds = max(0.0, float(occ.uncertain_seconds or 0.0) - reclassified)
                            occ.absent_seconds = float(occ.absent_seconds or 0.0) + reclassified + dt
                            self._append_interval(summary, start_sec, end_sec, "absent")
                        else:
                            # Brief gap (< confirm_gap): uncertain occlusion tolerance, never departure
                            summary["last_obs_state"] = "uncertain"
                            occ.uncertain_seconds = float(occ.uncertain_seconds or 0.0) + dt
                            self._append_interval(summary, start_sec, end_sec, "uncertain")
                    elif summary["teacher_present_state"] == "away":
                        summary["last_obs_state"] = "absent"
                        occ.absent_seconds = float(occ.absent_seconds or 0.0) + dt
                        self._append_interval(summary, start_sec, end_sec, "absent")
                    else:
                        summary["last_obs_state"] = "absent"
                        occ.absent_seconds = float(occ.absent_seconds or 0.0) + dt
                        self._append_interval(summary, start_sec, end_sec, "absent")

            if elapsed_from_start > self.policy.attendance_deadline and occ.role_confirmed_at is None:
                if summary["no_data_frames"] > 0:
                    occ.lecture_status = "no_data"
                elif summary["uncertain_frames"] > 0:
                    occ.lecture_status = "uncertain_role"
                elif summary["healthy_frames"] > 0:
                    occ.lecture_status = "unattended_cutoff"
                    cutoff_ts = occ.scheduled_start_at + timedelta(seconds=self.policy.attendance_deadline)
                    self._emit_event_idempotent(
                        db, oid, sid, "unattended_cutoff", cutoff_ts,
                        detail="No confirmed teaching-role arrival within 15-minute cutoff with healthy camera coverage.",
                    )

            self._update_ratios(occ, obs_ts)
            occ.status_summary = summary
            self._sync_exception_reports(db, occ, room, summary)
            events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at.asc())))
            return _occurrence_status_dict(occ, room.room_code if room else None, events)

    def sync_presence(self, occurrence_id, session_id, ledger, elapsed, *, offset=0., final=False):
        """Project an authoritative source ledger onto the scheduled lecture clock."""
        oid, sid = _uuid(occurrence_id), _uuid(session_id)
        with Session(self.engine) as db, db.begin():
            occ = db.get(LectureOccurrence, oid, with_for_update=True)
            if occ is None:
                raise KeyError(occurrence_id)
            room = db.get(Classroom, occ.classroom_id)
            summary = dict(occ.status_summary or {})
            if summary.get("presence_session_id") not in (None, str(sid)):
                raise ValueError("This occurrence already has a presence ledger from another session")
            if summary.get("finalized"):
                events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at)))
                return _occurrence_status_dict(occ, room.room_code if room else None, events)
            duration = (occ.scheduled_end_at - occ.scheduled_start_at).total_seconds()
            until = duration if final else min(duration, max(0., elapsed + offset))
            policy = summary.setdefault("policy_snapshot", dict(self.report_policy))
            timeline = project_intervals(ledger["intervals"], until, offset=offset)
            previous_intervals = summary.get("intervals") or []
            totals = interval_totals(timeline)
            present = official_seconds(totals)
            summary.update(
                presence_version=VERSION, presence_session_id=str(sid), intervals=timeline,
                inferred_seconds=totals["inferred"], direct_present_seconds=totals["present"],
                healthy_frames=int(until > totals["no_data"]),
                revisions=ledger.get("revisions", []), finalized=final,
            )
            occ.present_seconds, occ.absent_seconds = present, totals["absent"]
            occ.uncertain_seconds, occ.no_data_seconds = totals["unknown"], totals["no_data"]
            def clock(seconds):
                return occ.scheduled_start_at.astimezone(timezone.utc) + timedelta(seconds=seconds)
            if not final and timeline and timeline[-1]["state"] == "no_data":
                gap_start = timeline[-1]["start"]
                if until - gap_start >= 2.5:
                    self._emit_event_idempotent(db, oid, sid, "camera_no_data", clock(gap_start),
                                                event_key=f"camera_no_data:{gap_start:.3f}")
            elif (not final and timeline and previous_intervals and previous_intervals[-1]["state"] == "no_data"
                    and previous_intervals[-1]["end"] - previous_intervals[-1]["start"] >= 2.5):
                gap = previous_intervals[-1]
                self._emit_event_idempotent(db, oid, sid, "camera_reconnected", clock(timeline[-1]["start"]),
                                            event_key=f"camera_reconnected:{gap['start']:.3f}")
            deadline = min(duration, policy["arrival_window_seconds"])
            cutoff = interval_totals(project_intervals(timeline, deadline))
            unattended = until >= deadline and abs(cutoff["absent"] - deadline) <= 1e-6
            source_arrival = ledger.get("arrival_at")
            delay = 0.0
            if source_arrival is not None:
                delay = max(0., source_arrival + offset)
                first_support = next((span for span in timeline if State(span["state"]) in SUPPORTED), None)
                if first_support is None or delay >= duration or delay > until:
                    source_arrival = None
                elif source_arrival + offset < 0:
                    delay = first_support["start"]
            if source_arrival is not None:
                arrived, confirmed = clock(delay), clock(max(delay, (ledger.get("arrival_confirmed_at") or 0.) + offset))
                occ.first_observed_at, occ.role_confirmed_at = arrived, confirmed
                occ.delay_seconds = delay
                for kind, stamp in (("first_observation", arrived), ("role_confirmed", confirmed)):
                    self._emit_event_idempotent(db, oid, sid, kind, stamp, confirmed_at=confirmed, delay_seconds=delay)
                if delay <= policy["arrival_grace_seconds"]:
                    status = "on_time"
                elif delay <= policy["arrival_window_seconds"]:
                    status = "late_start"
                elif unattended or occ.lecture_status in {"unattended_cutoff", "late_arrival_after_cutoff"}:
                    status = "late_arrival_after_cutoff"
                    occ.subsequent_arrival_at = arrived
                else:
                    status = "post_cutoff_needs_review"
                event = {"on_time": "on_time_start", "late_arrival_after_cutoff": "subsequent_arrival"}.get(status, status)
                self._emit_event_idempotent(db, oid, sid, event, arrived, confirmed_at=confirmed, delay_seconds=delay)
            elif unattended:
                status = "unattended_cutoff"
            elif until >= deadline and cutoff["no_data"] > 0:
                status = "no_data"
            elif until >= deadline:
                status = "uncertain_role"
            else:
                status = "awaiting_arrival"
            if unattended and status in {"unattended_cutoff", "late_arrival_after_cutoff"}:
                self._emit_event_idempotent(db, oid, sid, "unattended_cutoff", clock(deadline))
            occ.lecture_status = status
            summary["start_status"] = {
                "on_time": "Started on time", "late_start": "Late start",
                "unattended_cutoff": "Not attended", "no_data": "No data",
                "late_arrival_after_cutoff": "Not attended within 15m (subsequent arrival)",
                "post_cutoff_needs_review": "Arrival after cutoff (earlier coverage incomplete)",
            }.get(status, "Needs review" if until >= deadline else "Awaiting arrival")

            departures = []
            for dep in ledger.get("departures", []):
                when = dep["at"] + offset
                if not 0 <= when < until:
                    continue
                confirmed = dep["confirmed_at"] + offset
                if confirmed > until + 1e-6:
                    continue
                ret = dep.get("return_at")
                ret_confirmed = dep.get("return_confirmed_at")
                returned = clock(ret + offset) if ret is not None and ret + offset <= until else None
                returned_confirmed = (clock(ret_confirmed + offset) if returned is not None
                                      and ret_confirmed is not None else returned)
                key = len(departures) + 1
                happened = clock(when)
                departures.append(dict(index=key, at=happened.isoformat(), confirmed_at=clock(confirmed).isoformat(),
                                       return_at=returned.isoformat() if returned else None,
                                       return_confirmed_at=returned_confirmed.isoformat() if returned_confirmed else None))
                self._emit_event_idempotent(db, oid, sid, "departure", happened, event_key=f"departure:{key}",
                                            confirmed_at=clock(confirmed))
                if returned:
                    self._emit_event_idempotent(db, oid, sid, "return", returned, event_key=f"return:{key}",
                                                confirmed_at=returned_confirmed)
            summary["departures"] = departures
            summary["canonical_evaluated_at"] = clock(until).isoformat()
            self._update_ratios(occ, clock(until), minimum_ratio=policy["presence_criterion"])
            if not final and until < duration and occ.criterion_75_status != "YES":
                occ.criterion_75_status = "PENDING / UNCERTAIN"
            if final:
                self._emit_event_idempotent(db, oid, sid, "lecture_ended", occ.scheduled_end_at,
                                            confirmed_at=datetime.now(timezone.utc))
            self._sync_exception_reports(db, occ, room, summary)
            occ.status_summary = summary
            events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at)))
            return _occurrence_status_dict(occ, room.room_code if room else None, events)

    def finalize_occurrence(self, occurrence_id: str, *, finalized_at: datetime | None = None, session_id: str | None = None) -> dict[str, Any]:
        oid = _uuid(occurrence_id)
        sid = _uuid(session_id) if session_id else None
        fin_ts = (finalized_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with Session(self.engine) as db, db.begin():
            occ = db.get(LectureOccurrence, oid, with_for_update=True)
            if not occ:
                raise KeyError(occurrence_id)
            room = db.get(Classroom, occ.classroom_id)
            if (occ.status_summary or {}).get("finalized"):
                events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at)))
                return _occurrence_status_dict(occ, room.room_code if room else None, events)
            if fin_ts < occ.scheduled_end_at:
                raise ValueError("The scheduled lecture is still in progress")
            dur = max(1.0, (occ.scheduled_end_at - occ.scheduled_start_at).total_seconds())
            summary = dict(occ.status_summary or {})
            if summary.get("presence_version") == VERSION:
                timeline = project_intervals(summary["intervals"], dur)
                summary.update(intervals=timeline, finalized=True, canonical_evaluated_at=occ.scheduled_end_at.isoformat())
                occ.no_data_seconds = interval_totals(timeline)["no_data"]
                if not occ.early_end_status:
                    occ.early_end_status = "needs_review"
                self._update_ratios(occ, occ.scheduled_end_at,
                                    minimum_ratio=(summary.get("policy_snapshot") or {}).get("presence_criterion"))
                self._emit_event_idempotent(db, oid, sid, "lecture_ended", occ.scheduled_end_at, confirmed_at=fin_ts)
                self._sync_exception_reports(db, occ, room, summary)
                occ.status_summary = summary
                events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at)))
                return _occurrence_status_dict(occ, room.room_code if room else None, events)
            self._update_ratios(occ, max(fin_ts, occ.scheduled_end_at))

            early = next((dep for dep in summary.get("departures", []) if (
                occ.scheduled_end_at - datetime.fromisoformat(dep["at"])
            ).total_seconds() > self.policy.end_grace), None)
            if early:
                occ.early_end_status = "ended_early"
                occ.lecture_status = "ended_early"
                self._emit_event_idempotent(
                    db, oid, sid, "early_end", datetime.fromisoformat(early["at"]),
                    confirmed_at=datetime.fromisoformat(early["confirmed_at"]) if early.get("confirmed_at") else fin_ts,
                    detail=f"Final departure occurred >{int(self.policy.end_grace // 60)} min before scheduled end.",
                )
            elif float(occ.present_seconds or 0.0) > 0 and (float(occ.uncertain_seconds or 0.0) + float(occ.no_data_seconds or 0.0)) <= dur * 0.25:
                occ.early_end_status = "ended_on_time"
            else:
                occ.early_end_status = "needs_review"

            self._emit_event_idempotent(
                db, oid, sid, "lecture_ended", occ.scheduled_end_at,
                confirmed_at=fin_ts,
                detail=f"Scheduled period ended. 75% criterion: {occ.criterion_75_status}.",
            )
            self._sync_exception_reports(db, occ, room, dict(occ.status_summary or {}))
            events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at.asc())))
            return _occurrence_status_dict(occ, room.room_code if room else None, events)

    def get_occurrence_status(self, occurrence_id: str) -> dict[str, Any] | None:
        oid = _uuid(occurrence_id)
        with Session(self.engine) as db:
            occ = db.get(LectureOccurrence, oid)
            if not occ:
                return None
            room = db.get(Classroom, occ.classroom_id)
            events = list(db.scalars(select(LectureEvent).where(LectureEvent.lecture_occurrence_id == oid).order_by(LectureEvent.event_at.asc())))
            return _occurrence_status_dict(occ, room.room_code if room else None, events)


class ScheduledLectureMonitor:
    """Automatically starts, runs, and finalizes LiveFeedManager for scheduled classrooms."""

    def __init__(
        self,
        *,
        live_feed: Any,
        webcam: Any,
        monitor: Any,
        poll_interval_seconds: float = 15.0,
        now_fn: Callable[[], datetime] | None = None,
        transition_lock=None,
    ) -> None:
        self.live_feed = live_feed
        self.webcam = webcam
        self.monitor = monitor
        self.poll_interval = poll_interval_seconds
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self.engine = get_engine()
        self.punctuality = LecturePunctualityEngine()
        self.transition_lock = transition_lock or threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.active_occurrence_id: str | None = None
        self.active_session_id: str | None = None
        self._materialized_minute: datetime | None = None
        self._maintenance_day: date | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def tick(self) -> None:
        with self.transition_lock:
            self._tick(self.now_fn())

    def _tick(self, now: datetime) -> None:
        if self.active_occurrence_id and self.active_session_id:
            occurrence_id, session_id = self.active_occurrence_id, self.active_session_id
            with Session(self.engine) as db:
                occ = db.get(LectureOccurrence, _uuid(occurrence_id))
                if occ is not None and occ.lecture_status != "cancelled" and now < occ.scheduled_end_at:
                    return
                finalize = occ is not None and occ.lecture_status != "cancelled"
            try:
                if self.live_feed.active:
                    self.live_feed.stop(session_id, finalized_at=now)
                self.live_feed.disconnect()
                if finalize:
                    persist(lambda: self.punctuality.finalize_occurrence(
                        occurrence_id, finalized_at=now, session_id=session_id),
                        session_id=session_id, stage="scheduled_punctuality")
            except Exception as exc:
                log_failure(session_id, "scheduled_finalization", exc)
                return
            self.active_occurrence_id = self.active_session_id = None

        if self.live_feed.active or self.webcam.active or (self.monitor.worker and self.monitor.worker.is_alive()):
            return

        self._recover_expired(now)
        from .classroom_timetable import TimetableRepository

        closed = TimetableRepository.closed_dates()
        minute = now.replace(second=0, microsecond=0)
        if self._materialized_minute != minute:
            TimetableRepository().materialize_due_recurring(now)
            self._materialized_minute = minute
        with Session(self.engine) as db:
            due = db.execute(
                select(LectureOccurrence, Classroom)
                .join(Classroom, Classroom.id == LectureOccurrence.classroom_id)
                .where(LectureOccurrence.scheduled_start_at <= now, LectureOccurrence.scheduled_end_at > now,
                       LectureOccurrence.lecture_status != "cancelled", Classroom.camera_stream_url.is_not(None))
                .order_by(LectureOccurrence.scheduled_start_at, LectureOccurrence.id)
            ).all()
            for occurrence, room in due:
                if not room.camera_stream_url or occurrence.occurrence_date in closed:
                    continue
                occ_id = str(occurrence.id)
                job_id = uuid.uuid5(uuid.NAMESPACE_URL, f"classpulse/scheduled-monitoring/{occ_id}")
                summary = occurrence.status_summary or {}
                if summary.get("finalized") or summary.get("presence_session_id") not in (None, str(job_id)):
                    continue
                old_job = db.get(AnalysisSession, job_id)
                if old_job and old_job.lifecycle_status not in {"CREATED", "RUNNING"}:
                    continue
                try:
                    resolved_url = resolve_stream_credentials(room.camera_stream_url, room.camera_credential_ref)
                    self.live_feed.start(job_id.hex, stream_url=resolved_url, lecture_occurrence_id=occ_id,
                                         scheduled_at=now)
                except PermissionError as exc:
                    log_failure(occ_id, "scheduled_credentials", exc)
                    continue
                except Exception as exc:
                    log_failure(job_id.hex, "scheduled_start", exc)
                    continue
                self.active_occurrence_id = occ_id
                self.active_session_id = job_id.hex
                return
        self._idle_retention(now)

    def _idle_retention(self, now: datetime) -> None:
        mode = os.getenv("CLASSPULSE_AUTO_RETENTION", "").strip().lower()
        if mode not in {"preview", "apply"} or self._maintenance_day == now.date():
            return
        from .data_management import retention_cleanup
        from .models import SecurityAuditLog

        actor = f"scheduled-retention-{mode}"
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        with Session(self.engine) as db:
            previous = db.scalar(select(SecurityAuditLog.id).where(
                SecurityAuditLog.actor_admin_id == actor, SecurityAuditLog.action == "retention_cleanup",
                SecurityAuditLog.created_at >= day_start,
            ).limit(1))
        if previous is None:
            retention_cleanup(
                root=self.live_feed.root, dry_run=mode == "preview", actor_id=actor,
                observation_days=int(os.getenv("CLASSPULSE_RETENTION_OBSERVATION_DAYS", "30")),
                artifact_days=int(os.getenv("CLASSPULSE_RETENTION_TEMP_DAYS", "90")),
                audit_preview=mode == "preview",
            )
        self._maintenance_day = now.date()

    def _recover_expired(self, now: datetime) -> None:
        from .report_completion import complete_analysis_report
        from .repositories import StudioRepository

        with Session(self.engine) as db:
            rows = db.scalars(select(AnalysisSession).join(
                LectureOccurrence, AnalysisSession.lecture_occurrence_id == LectureOccurrence.id,
            ).where(AnalysisSession.lifecycle_status.in_(("RUNNING", "FINALIZING")),
                    AnalysisSession.source_type == "live_feed",
                    AnalysisSession.snapshot["scheduled_monitoring"].astext == "true",
                    LectureOccurrence.lecture_status != "cancelled", LectureOccurrence.scheduled_end_at <= now))
            snapshots = [dict(row.snapshot) for row in rows if row.snapshot]
        repo = StudioRepository()
        for snapshot in snapshots:
            sid = snapshot["session_id"]
            try:
                if snapshot["lifecycle"] == "RUNNING":
                    elapsed = snapshot["elapsed"]
                    ledger = snapshot.get("presence_ledger") or {"intervals": [], "departures": []}
                    snapshot.update(lifecycle="FINALIZING", analysis_complete=True, finalize_scheduled=True,
                                    presence_ledger=ledger, report_ready=False, report_status="generating",
                                    expected_observation_count=repo.observation_count(sid), duration=elapsed)
                    persist(lambda: repo.save_snapshot(snapshot), session_id=sid, stage="scheduled_recovery")
                complete_analysis_report(self.live_feed.root, sid)
            except Exception as exc:
                log_failure(sid, "scheduled_recovery", exc)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:
                log_failure(self.active_session_id or "scheduler", "scheduled_tick", exc)
            self._stop.wait(self.poll_interval)


class PunctualityStateMachine:
    """Per-second punctuality & presence state machine backed by configs/classpulse.yaml."""

    def __init__(
        self,
        *,
        scheduled_start: datetime,
        scheduled_end: datetime,
        room_code: str,
        subject: str,
        faculty_name: str,
        session_id: str | None = None,
        config: dict[str, dict[str, float]] | None = None,
        on_report: Any = None,
    ) -> None:
        from .core.config import load_classpulse_config

        cfg = config or load_classpulse_config()
        pres = cfg["presence"]
        punc = cfg["punctuality"]
        self.teacher_present_conf = float(pres["teacher_present_conf"])
        self.arrival_confirm_sec = float(pres["arrival_confirm_sec"])
        self.departure_confirm_sec = float(pres["departure_confirm_sec"])
        self.no_data_after_sec = float(pres["no_data_after_sec"])
        self.on_time_grace_min = float(punc["on_time_grace_min"])
        self.not_attended_after_min = float(punc["not_attended_after_min"])
        self.early_end_cutoff_min = float(punc["early_end_cutoff_min"])
        self.presence_criterion = float(punc["presence_criterion"])

        self.scheduled_start = scheduled_start
        self.scheduled_end = scheduled_end
        self.room_code = room_code
        self.subject = subject
        self.faculty_name = faculty_name
        self.session_id = session_id or uuid.uuid4().hex[:8]
        self.on_report = on_report

        self.arrived = False
        self.actual_start_ts: datetime | None = None
        self.first_supported_appearance_at: datetime | None = None
        self.arrival_confirmed_at: datetime | None = None
        self.arrival_evidence_url: str | None = None
        self.arrival_before_recording_possible = False
        self.start_status = "Pending"
        self.end_status = "Pending"
        self.departed = False
        self.departure_ts: datetime | None = None
        self.return_ts: datetime | None = None

        from collections import deque
        self._obs_history: deque[dict[str, Any]] = deque(maxlen=900)
        self._first_frame_ts: datetime | None = None
        self._consec_present_sec = 0.0
        self._consec_absent_sec = 0.0
        self._no_data_gap_sec = 0.0
        self._candidate_arrival_ts: datetime | None = None
        self._candidate_arrival_track: str | None = None
        self._candidate_arrival_ev: str | None = None
        self._candidate_departure_ts: datetime | None = None
        self._candidate_return_ts: datetime | None = None
        self._last_t: datetime | None = None

        self.present_sec = 0.0
        self.absent_sec = 0.0
        self.no_data_sec = 0.0
        self.reports: dict[str, dict[str, Any]] = {}
        self._csr_id = f"CSR-{scheduled_start.strftime('%Y%m%d')}-{room_code}-{self.session_id[:4]}"
        self._eer_id = f"EER-{scheduled_start.strftime('%Y%m%d')}-{room_code}-{self.session_id[:4]}"

    def _emit(self, key: str, payload: dict[str, Any]) -> None:
        self.reports[key] = payload
        if callable(self.on_report):
            self.on_report(payload)

    def step(
        self,
        t: datetime,
        teacher_present: bool | None,
        confidence: float | None = None,
        *,
        camera_ok: bool = True,
        evidence_frame_url: str | None = None,
        track_id: str | None = None,
        neural_detected: bool = True,
    ) -> dict[str, Any]:
        if self._last_t is not None and t <= self._last_t:
            return self.summary(now=self._last_t)
        dt = 1.0 if self._last_t is None else max(0.0, (t - self._last_t).total_seconds())
        self._last_t = t
        if self._first_frame_ts is None:
            self._first_frame_ts = t

        if not camera_ok or teacher_present is None:
            self.no_data_sec += dt
            self._no_data_gap_sec += dt
            self._consec_present_sec = 0.0
            self._candidate_arrival_ts = None
            self._candidate_return_ts = None
            self._obs_history.append({"t": t, "track_id": track_id, "present": None, "conf": None, "ev": evidence_frame_url})
            if not self.arrived and self._no_data_gap_sec > self.no_data_after_sec:
                self.start_status = "No data"
            return self.summary(now=t)

        self._no_data_gap_sec = 0.0
        # The input is a presence decision. Confidence is descriptive evidence.
        is_present = bool(teacher_present)
        self._obs_history.append({
            "t": t,
            "track_id": track_id,
            "present": is_present,
            "conf": float(confidence) if (neural_detected and confidence is not None) else None,
            "ev": evidence_frame_url,
        })

        if is_present:
            if not self.arrived and self._candidate_arrival_track != track_id:
                self._consec_present_sec = 0.0
                self._candidate_arrival_ts = None
                self._candidate_arrival_ev = None
            self._candidate_arrival_track = track_id
            self.present_sec += dt
            self._consec_absent_sec = 0.0
            self._candidate_departure_ts = None
            self._consec_present_sec += dt

            if not self.arrived:
                if self._candidate_arrival_ts is None:
                    self._candidate_arrival_ts = t
                    self._candidate_arrival_ev = evidence_frame_url
                if self._consec_present_sec >= self.arrival_confirm_sec:
                    self.arrived = True
                    recovered_ts = self._candidate_arrival_ts
                    recovered_ev = self._candidate_arrival_ev or evidence_frame_url
                    if track_id is not None:
                        for obs in self._obs_history:
                            if obs.get("track_id") == track_id and obs.get("present"):
                                if obs["t"] < recovered_ts:
                                    recovered_ts = obs["t"]
                                    if obs.get("ev"):
                                        recovered_ev = obs["ev"]
                                break
                    self.first_supported_appearance_at = recovered_ts
                    self.actual_start_ts = recovered_ts
                    self.arrival_confirmed_at = t
                    self.arrival_evidence_url = recovered_ev
                    if self._first_frame_ts is not None and recovered_ts <= self._first_frame_ts:
                        self.arrival_before_recording_possible = True
                    delay_min = max(0.0, (recovered_ts - self.scheduled_start).total_seconds() / 60.0)
                    existing_csr = self.reports.get("class_start")
                    if existing_csr and existing_csr.get("status") == "Not attended" and delay_min <= self.not_attended_after_min:
                        new_status = "Started on time" if delay_min <= self.on_time_grace_min else "Late start"
                        self.start_status = new_status
                        rep = dict(existing_csr)
                        rep["original_generated_at"] = rep.get("original_generated_at") or rep.get("confirmed_at")
                        rep["original_status"] = "Not attended"
                        rep["corrected_status"] = new_status
                        rep["correction_reason"] = "Delayed teacher recognition recovered earlier supported arrival timestamp."
                        rep["supporting_evidence"] = recovered_ev
                        rep["corrected_at"] = t.isoformat()
                        rep["actual_start"] = recovered_ts.isoformat()
                        rep["first_supported_appearance_at"] = recovered_ts.isoformat()
                        rep["estimated_arrival_at"] = recovered_ts.isoformat()
                        rep["late_minutes"] = round(delay_min, 1) if new_status == "Late start" else 0.0
                        rep["status"] = new_status
                        self._emit("class_start", rep)
                    elif delay_min <= self.on_time_grace_min:
                        self.start_status = "Started on time"
                    elif delay_min <= self.not_attended_after_min:
                        self.start_status = "Late start"
                        self._emit(
                            "class_start",
                            {
                                "report_id": self._csr_id,
                                "report_type": "class_start",
                                "room_code": self.room_code,
                                "subject": self.subject,
                                "faculty_name": self.faculty_name,
                                "scheduled_start": self.scheduled_start.isoformat(),
                                "actual_start": recovered_ts.isoformat(),
                                "first_supported_appearance_at": recovered_ts.isoformat(),
                                "estimated_arrival_at": recovered_ts.isoformat(),
                                "late_minutes": round(delay_min, 1),
                                "status": "Late start",
                                "confirmed_at": t.isoformat(),
                                "generated_at": t.isoformat(),
                                "evidence_frame_url": recovered_ev,
                            },
                        )
                    else:
                        self.start_status = "Not attended"
                        self._emit(
                            "class_start",
                            {
                                "report_id": self._csr_id,
                                "report_type": "class_start",
                                "room_code": self.room_code,
                                "subject": self.subject,
                                "faculty_name": self.faculty_name,
                                "scheduled_start": self.scheduled_start.isoformat(),
                                "actual_start": "Not attended",
                                "subsequent_arrival_at": recovered_ts.isoformat(),
                                "first_supported_appearance_at": recovered_ts.isoformat(),
                                "late_minutes": None,
                                "status": "Not attended",
                                "confirmed_at": (
                                    self.scheduled_start + timedelta(minutes=self.not_attended_after_min)
                                ).isoformat(),
                                "generated_at": (
                                    self.scheduled_start + timedelta(minutes=self.not_attended_after_min)
                                ).isoformat(),
                                "evidence_frame_url": recovered_ev,
                            },
                        )
            elif self.departed:
                if self._candidate_return_ts is None:
                    self._candidate_return_ts = t
                if self._consec_present_sec >= self.arrival_confirm_sec:
                    self.departed = False
                    self.return_ts = self._candidate_return_ts
                    if "early_end" in self.reports:
                        rep = dict(self.reports["early_end"])
                        rep["returned_at"] = self.return_ts.isoformat()
                        rep["ended_early"] = False
                        rep["status"] = "Early departure (returned)"
                        self._emit("early_end", rep)
        else:
            self.absent_sec += dt
            self._consec_present_sec = 0.0
            self._candidate_arrival_ts = None
            self._candidate_return_ts = None

            elapsed_min = (t - self.scheduled_start).total_seconds() / 60.0
            if not self.arrived and elapsed_min >= self.not_attended_after_min and self.start_status not in ("No data", "Not attended"):
                self.start_status = "Not attended"
                self._emit(
                    "class_start",
                    {
                        "report_id": self._csr_id,
                        "report_type": "class_start",
                        "room_code": self.room_code,
                        "subject": self.subject,
                        "faculty_name": self.faculty_name,
                        "scheduled_start": self.scheduled_start.isoformat(),
                        "actual_start": "Not attended",
                        "late_minutes": None,
                        "status": "Not attended",
                        "confirmed_at": t.isoformat(),
                        "evidence_frame_url": evidence_frame_url,
                    },
                )
            elif self.arrived and not self.departed:
                self._consec_absent_sec += dt
                if self._candidate_departure_ts is None:
                    self._candidate_departure_ts = t
                if self._consec_absent_sec >= self.departure_confirm_sec:
                    self.departed = True
                    self.departure_ts = self._candidate_departure_ts
                    self.return_ts = None
                    left_early_min = (self.scheduled_end - self.departure_ts).total_seconds() / 60.0
                    if left_early_min > self.early_end_cutoff_min:
                        self.end_status = "Ended early"
                        self._emit(
                            "early_end",
                            {
                                "report_id": self._eer_id,
                                "report_type": "early_end",
                                "room_code": self.room_code,
                                "subject": self.subject,
                                "faculty_name": self.faculty_name,
                                "scheduled_end": self.scheduled_end.isoformat(),
                                "departure_at": self.departure_ts.isoformat(),
                                "left_early_minutes": round(left_early_min, 1),
                                "returned_at": None,
                                "ended_early": True,
                                "status": "Ended early",
                                "confirmed_at": t.isoformat(),
                                "evidence_frame_url": evidence_frame_url,
                            },
                        )

        return self.summary(now=t)

    def finalize(self, t: datetime | None = None) -> dict[str, Any]:
        now = t or self.scheduled_end
        if self.start_status == "Pending":
            self.start_status = "No data" if (self.no_data_sec > 0 and self.present_sec == 0 and self.absent_sec == 0) else "Not attended"
        if self.start_status in ("Not attended", "No data"):
            self.end_status = self.start_status
        elif self.departed and self.departure_ts is not None and (self.scheduled_end - self.departure_ts).total_seconds() > self.early_end_cutoff_min * 60:
            self.end_status = "Ended early"
        else:
            self.end_status = "Ended on time"
        return self.summary(now=now)

    def summary(self, *, now: datetime | None = None) -> dict[str, Any]:
        total_sec = max(1.0, (self.scheduled_end - self.scheduled_start).total_seconds())
        ratio = self.present_sec / total_sec
        upper_ratio = min(1.0, (self.present_sec + self.no_data_sec) / total_sec)
        observed_sec = self.present_sec + self.absent_sec
        coverage_pct = round((observed_sec / total_sec) * 100.0, 1)
        if ratio >= self.presence_criterion:
            crit = "YES"
        elif upper_ratio < self.presence_criterion:
            crit = "NO"
        else:
            crit = "UNDETERMINED"
        return {
            "room_code": self.room_code,
            "subject": self.subject,
            "faculty_name": self.faculty_name,
            "scheduled_start": self.scheduled_start.isoformat(),
            "scheduled_end": self.scheduled_end.isoformat(),
            "first_supported_appearance_at": self.first_supported_appearance_at.isoformat() if self.first_supported_appearance_at else None,
            "estimated_arrival_at": self.actual_start_ts.isoformat() if self.actual_start_ts else None,
            "arrival_confirmed_at": self.arrival_confirmed_at.isoformat() if self.arrival_confirmed_at else None,
            "arrival_evidence_url": self.arrival_evidence_url,
            "arrival_before_recording_possible": self.arrival_before_recording_possible,
            "start_status": self.start_status,
            "end_status": self.end_status,
            "present_minutes": round(self.present_sec / 60.0, 1),
            "present_pct": round(ratio * 100.0, 1),
            "presence_lower_pct": round(ratio * 100.0, 1),
            "presence_upper_pct": round(upper_ratio * 100.0, 1),
            "coverage_pct": coverage_pct,
            "reached_75_pct": ratio >= self.presence_criterion,
            "criterion_75_status": crit,
            "no_data_minutes": round(self.no_data_sec / 60.0, 1),
            "reports": list(self.reports.values()),
        }
