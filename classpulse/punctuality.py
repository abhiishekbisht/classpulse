"""Automatic lecture start, punctuality state machine, and scheduled classroom feed monitor."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Any, Callable
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .calibration import CameraCalibration
from .database import get_engine
from .models import Classroom, LectureEvent, LectureOccurrence
from .policy import Policy

logger = logging.getLogger(__name__)


def _uuid(val: str | uuid.UUID) -> uuid.UUID:
    return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))


def _event_dict(ev: LectureEvent) -> dict[str, Any]:
    return {
        "id": str(ev.id),
        "event_type": ev.event_type,
        "event_at": ev.event_at.isoformat(),
        "confirmed_at": ev.confirmed_at.isoformat() if ev.confirmed_at else None,
        "delay_seconds": ev.delay_seconds,
        "detail": ev.detail,
    }


def _occurrence_status_dict(occ: LectureOccurrence, room_code: str | None, events: list[LectureEvent]) -> dict[str, Any]:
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
        "delay_seconds": occ.delay_seconds,
        "status_summary": occ.status_summary or {},
        "events": [_event_dict(e) for e in events],
    }


class LecturePunctualityEngine:
    """Evaluates lecture start & punctuality rules using Policy (5m grace, 15m cutoff) and persists idempotent events."""

    def __init__(self, policy: Policy | None = None) -> None:
        self.policy = policy or Policy()
        self.engine = get_engine()

    @staticmethod
    def _emit_event_idempotent(
        db: Session,
        occ_id: uuid.UUID,
        session_id: uuid.UUID | None,
        event_type: str,
        event_at: datetime,
        *,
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
                event_at=event_at,
                confirmed_at=confirmed_at,
                delay_seconds=delay_seconds,
                detail=detail,
                metadata_json=metadata_json,
            )
            .on_conflict_do_nothing(constraint="uq_lecture_events_occ_type")
        )
        db.execute(stmt)

    @staticmethod
    def _in_teaching_or_entrance(detections: list[dict[str, Any]], calibration: CameraCalibration | None, fw: int | None, fh: int | None) -> bool:
        if not detections:
            return False
        if calibration is None or not fw or not fh:
            return True
        for det in detections:
            box = det.get("box_xyxy") or det.get("bbox")
            if not box or len(box) != 4:
                continue
            cx = ((float(box[0]) + float(box[2])) * 0.5) / float(fw)
            cy = float(box[3]) / float(fh)
            pt = (min(1.0, max(0.0, cx)), min(1.0, max(0.0, cy)))
            if calibration.teaching_zone and CameraCalibration.contains(calibration.teaching_zone, pt):
                return True
            if calibration.entry_exit_doorway and CameraCalibration.contains(calibration.entry_exit_doorway, pt):
                return True
        return False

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
    ) -> dict[str, Any]:
        oid = _uuid(occurrence_id)
        sid = _uuid(session_id) if session_id else None
        obs_ts = observed_at.astimezone(timezone.utc)

        with Session(self.engine) as db, db.begin():
            occ = db.get(LectureOccurrence, oid)
            if not occ:
                raise KeyError(occurrence_id)
            room = db.get(Classroom, occ.classroom_id)
            cal = CameraCalibration.from_dict(room.calibration_json) if (room and room.calibration_json) else None

            summary = dict(occ.status_summary or {})
            summary.setdefault("healthy_frames", 0)
            summary.setdefault("no_data_frames", 0)
            summary.setdefault("uncertain_frames", 0)
            summary.setdefault("provisional_note", "Assigned faculty is timetable metadata; role evidence is provisional.")

            if occ.lecture_status == "scheduled":
                occ.lecture_status = "awaiting_arrival"
                self._emit_event_idempotent(
                    db, oid, sid, "lecture_started", occ.scheduled_start_at,
                    detail=f"Scheduled monitoring active for {occ.subject} ({room.room_code if room else ''}).",
                )

            elapsed_from_start = (obs_ts - occ.scheduled_start_at).total_seconds()
            zone_supported = self._in_teaching_or_entrance(detections or [], cal, frame_width, frame_height)

            if camera_health == "no_data" or observation_state == "no_data":
                summary["no_data_frames"] += 1
                self._emit_event_idempotent(
                    db, oid, sid, "camera_no_data", obs_ts,
                    detail="Stream interruption or unreadable camera frame; not treated as teacher absence.",
                )
                if occ.lecture_status in {"scheduled", "awaiting_arrival"}:
                    occ.lecture_status = "no_data"
            else:
                summary["healthy_frames"] += 1
                has_candidate = candidate_count > 0 or observation_state in {"candidate_uncertain", "teacher_selected", "confirmed_teacher"}
                if has_candidate and zone_supported:
                    if occ.first_observed_at is None or obs_ts < occ.first_observed_at:
                        occ.first_observed_at = obs_ts
                    self._emit_event_idempotent(
                        db, oid, sid, "first_observation", occ.first_observed_at,
                        delay_seconds=max(0.0, (occ.first_observed_at - occ.scheduled_start_at).total_seconds()),
                        detail="First teaching-role candidate observed in calibrated zone.",
                    )

                    is_confirmed = bool(role_confirmed) or observation_state in {"teacher_selected", "confirmed_teacher"}
                    if is_confirmed:
                        if occ.role_confirmed_at is None:
                            occ.role_confirmed_at = obs_ts
                        self._emit_event_idempotent(
                            db, oid, sid, "role_confirmed", occ.role_confirmed_at,
                            confirmed_at=occ.role_confirmed_at,
                            delay_seconds=max(0.0, (occ.first_observed_at - occ.scheduled_start_at).total_seconds()),
                            detail="Temporal/spatial role evidence confirmed teaching-role candidate (provisional).",
                        )

                        arrival_ref = occ.first_observed_at or obs_ts
                        delay = max(0.0, (arrival_ref - occ.scheduled_start_at).total_seconds())
                        if occ.lecture_status == "unattended_cutoff":
                            # Preserve unattended_cutoff and record subsequent arrival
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
                                # Confirmed after 15m without prior cutoff check -> emit cutoff & subsequent arrival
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
                        self._emit_event_idempotent(
                            db, oid, sid, "uncertain_role", obs_ts,
                            detail="Candidate observed without sufficient temporal/spatial confirmation.",
                        )
                elif has_candidate and not zone_supported:
                    summary["uncertain_frames"] += 1

            # Check 15-minute unattended cutoff if still awaiting_arrival / no_data
            if elapsed_from_start > self.policy.attendance_deadline and occ.role_confirmed_at is None:
                if summary["no_data_frames"] > 0 and summary["healthy_frames"] == 0:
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

            occ.status_summary = summary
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
    """Automatically starts and stops LiveFeedManager for scheduled classrooms with configured stream URLs."""

    def __init__(
        self,
        *,
        live_feed: Any,
        webcam: Any,
        monitor: Any,
        poll_interval_seconds: float = 15.0,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.live_feed = live_feed
        self.webcam = webcam
        self.monitor = monitor
        self.poll_interval = poll_interval_seconds
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self.engine = get_engine()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.active_occurrence_id: str | None = None
        self.active_session_id: str | None = None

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
        now = self.now_fn()
        # Stop active scheduled feed if occurrence ended
        if self.active_occurrence_id and self.active_session_id:
            with Session(self.engine) as db:
                occ = db.get(LectureOccurrence, _uuid(self.active_occurrence_id))
                if occ is None or now >= occ.scheduled_end_at:
                    try:
                        if self.live_feed.active:
                            self.live_feed.stop(self.active_session_id)
                        self.live_feed.disconnect()
                    except Exception:
                        logger.exception("Failed stopping scheduled lecture feed")
                    self.active_occurrence_id = None
                    self.active_session_id = None
            return

        # Skip if any operator worker is already active
        if self.live_feed.active or self.webcam.active or (self.monitor.worker and self.monitor.worker.is_alive()):
            return

        with Session(self.engine) as db:
            due = db.scalar(
                select(LectureOccurrence)
                .where(LectureOccurrence.scheduled_start_at <= now, LectureOccurrence.scheduled_end_at > now)
                .order_by(LectureOccurrence.scheduled_start_at.asc())
            )
            if not due:
                return
            room = db.get(Classroom, due.classroom_id)
            if not room or not room.camera_stream_url:
                return
            occ_id = str(due.id)
            stream_url = room.camera_stream_url

        # Do not auto-connect if URL credentials were redacted (`***@`)
        if "***@" in stream_url:
            return
        sid = uuid.uuid4().hex
        try:
            self.live_feed.start(sid, stream_url=stream_url, lecture_occurrence_id=occ_id)
            self.active_occurrence_id = occ_id
            self.active_session_id = sid
        except Exception as exc:
            logger.warning("Scheduled lecture %s auto-start deferred: %s", occ_id, exc)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                logger.exception("ScheduledLectureMonitor tick failed")
            self._stop.wait(self.poll_interval)
