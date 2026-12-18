"""PostgreSQL persistence and validation for Classrooms, Calibration, and Timetable."""
from __future__ import annotations

from datetime import date, datetime, time as dt_time, timezone
import os
import re
from typing import Any
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .calibration import CameraCalibration
from .database import get_engine
from .live_feed import sanitize_stream_url, validate_stream_url
from .models import Classroom, LectureOccurrence, SecurityAuditLog, TimetableSchedule

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _uuid(val: str | uuid.UUID) -> uuid.UUID:
    return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))


def _parse_hhmm(value: str, label: str) -> dt_time:
    m = TIME_RE.match((value or "").strip())
    if not m:
        raise ValueError(f"{label} must be in HH:MM (24-hour) format.")
    return dt_time(int(m.group(1)), int(m.group(2)))


def _zone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo((tz_name or "").strip())
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Choose a valid IANA timezone (e.g. Asia/Kolkata, UTC).") from exc


def _occurrence_bounds(occ_date: date, start_hhmm: str, end_hhmm: str, tz_name: str) -> tuple[datetime, datetime]:
    zone = _zone(tz_name)
    st = _parse_hhmm(start_hhmm, "Start time")
    et = _parse_hhmm(end_hhmm, "End time")
    if et <= st:
        raise ValueError("End time must be after start time.")
    local_start = datetime.combine(occ_date, st, tzinfo=zone)
    local_end = datetime.combine(occ_date, et, tzinfo=zone)
    return local_start.astimezone(timezone.utc), local_end.astimezone(timezone.utc)


def _calibration_status(cal_json: dict[str, Any] | None) -> tuple[bool, str]:
    if not isinstance(cal_json, dict) or not cal_json:
        return False, "uncalibrated"
    try:
        cal = CameraCalibration.from_dict(cal_json)
    except (ValueError, TypeError, KeyError):
        return False, "uncalibrated"
    if cal.teaching_zone:
        return True, "calibrated"
    return False, "partially_calibrated"


def _classroom_dict(row: Classroom) -> dict[str, Any]:
    calibrated, cal_status = _calibration_status(row.calibration_json)
    return {
        "id": str(row.id),
        "room_code": row.room_code,
        "department": row.department,
        "camera_label": row.camera_label,
        "camera_stream_url": sanitize_stream_url(row.camera_stream_url, include_query=False) if row.camera_stream_url else None,
        "has_live_camera": bool(row.camera_stream_url),
        "camera_credential_ref": row.camera_credential_ref,
        "calibration": row.calibration_json,
        "calibrated": calibrated,
        "calibration_status": cal_status,
        "calibration_updated_at": row.calibration_updated_at.isoformat() if row.calibration_updated_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _schedule_dict(row: TimetableSchedule, room_code: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "classroom_id": str(row.classroom_id),
        "room_code": room_code,
        "subject": row.subject,
        "assigned_faculty": row.assigned_faculty,
        "faculty_role_note": "Timetable metadata only; not a model-verified identity.",
        "schedule_kind": row.schedule_kind,
        "schedule_date": row.schedule_date.isoformat() if row.schedule_date and row.schedule_kind == "dated" else None,
        "effective_from": row.schedule_date.isoformat() if row.schedule_date and row.schedule_kind == "recurring" else None,
        "day_of_week": row.day_of_week,
        "start_time": row.start_time,
        "end_time": row.end_time,
        "timezone": row.timezone,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _occurrence_dict(row: LectureOccurrence, room_code: str | None = None, department: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "schedule_id": str(row.schedule_id) if row.schedule_id else None,
        "classroom_id": str(row.classroom_id),
        "room_code": room_code,
        "department": department,
        "subject": row.subject,
        "assigned_faculty": row.assigned_faculty,
        "faculty_role_note": "Timetable metadata only; not a model-verified identity.",
        "occurrence_date": row.occurrence_date.isoformat(),
        "timezone": row.timezone,
        "scheduled_start_at": row.scheduled_start_at.isoformat(),
        "scheduled_end_at": row.scheduled_end_at.isoformat(),
        "status": row.lecture_status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


class ClassroomRepository:
    def __init__(self) -> None:
        self.engine = get_engine()

    def list_classrooms(self) -> list[dict[str, Any]]:
        with Session(self.engine) as db:
            rows = list(db.scalars(select(Classroom).order_by(Classroom.room_code.asc())))
            return [_classroom_dict(r) for r in rows]

    def get_classroom(self, classroom_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as db:
            row = db.get(Classroom, _uuid(classroom_id))
            return _classroom_dict(row) if row else None

    def create_classroom(
        self,
        *,
        room_code: str,
        department: str,
        camera_label: str | None = None,
        camera_stream_url: str | None = None,
        camera_credential_ref: str | None = None,
    ) -> dict[str, Any]:
        code = (room_code or "").strip()
        dept = (department or "").strip()
        if not code or not dept:
            raise ValueError("Room ID and department are required.")
        stored_url = None
        if camera_stream_url and camera_stream_url.strip():
            stored_url = sanitize_stream_url(validate_stream_url(camera_stream_url.strip()))
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            existing = db.scalar(select(Classroom).where(Classroom.room_code == code))
            if existing:
                raise ValueError(f"Classroom {code} already exists.")
            row = Classroom(
                room_code=code,
                department=dept,
                camera_label=(camera_label or "").strip() or None,
                camera_stream_url=stored_url,
                camera_credential_ref=(camera_credential_ref or "").strip() or None,
            )
            db.add(row)
            db.flush()
            db.refresh(row)
            return _classroom_dict(row)

    def update_classroom(
        self,
        classroom_id: str,
        *,
        room_code: str | None = None,
        department: str | None = None,
        camera_label: str | None = None,
        camera_stream_url: str | None = None,
        camera_credential_ref: str | None = None,
    ) -> dict[str, Any]:
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            row = db.get(Classroom, _uuid(classroom_id))
            if not row:
                raise KeyError(classroom_id)
            if room_code is not None:
                code = room_code.strip()
                if not code:
                    raise ValueError("Room ID cannot be empty.")
                dup = db.scalar(select(Classroom).where(Classroom.room_code == code, Classroom.id != row.id))
                if dup:
                    raise ValueError(f"Classroom {code} already exists.")
                row.room_code = code
            if department is not None:
                dept = department.strip()
                if not dept:
                    raise ValueError("Department cannot be empty.")
                row.department = dept
            if camera_label is not None:
                row.camera_label = camera_label.strip() or None
            if camera_stream_url is not None:
                row.camera_stream_url = (
                    sanitize_stream_url(validate_stream_url(camera_stream_url.strip()))
                    if camera_stream_url.strip()
                    else None
                )
            if camera_credential_ref is not None:
                row.camera_credential_ref = camera_credential_ref.strip() or None
            db.flush()
            db.refresh(row)
            return _classroom_dict(row)

    def delete_classroom(self, classroom_id: str) -> None:
        with Session(self.engine) as db, db.begin():
            row = db.get(Classroom, _uuid(classroom_id))
            if not row:
                raise KeyError(classroom_id)
            db.delete(row)

    def save_calibration(self, classroom_id: str, calibration_data: dict[str, Any]) -> dict[str, Any]:
        # Validate polygon geometry using existing calibration.py
        CameraCalibration.from_dict(calibration_data)
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            row = db.get(Classroom, _uuid(classroom_id))
            if not row:
                raise KeyError(classroom_id)
            row.calibration_json = calibration_data
            row.calibration_updated_at = datetime.now(timezone.utc)
            db.flush()
            db.refresh(row)
            return _classroom_dict(row)


class TimetableRepository:
    def __init__(self) -> None:
        self.engine = get_engine()

    @staticmethod
    def closed_dates() -> set[date]:
        return {date.fromisoformat(value.strip()) for value in os.getenv("CLASSPULSE_CLOSED_DATES", "").split(",")
                if value.strip()}

    @staticmethod
    def _slot(schedule: TimetableSchedule) -> tuple:
        return (schedule.classroom_id, schedule.day_of_week, schedule.start_time, schedule.end_time, schedule.timezone)

    @staticmethod
    def _schedules_conflict(a_kind: str, a_date: date | None, a_dow: int | None, a_start: str, a_end: str, b: TimetableSchedule) -> bool:
        if not (a_start < b.end_time and b.start_time < a_end):
            return False
        if a_kind == "dated" and b.schedule_kind == "dated":
            return a_date == b.schedule_date
        if a_kind == "recurring" and b.schedule_kind == "recurring":
            return a_dow == b.day_of_week
        if a_kind == "dated" and b.schedule_kind == "recurring" and a_date is not None:
            return a_date.weekday() == b.day_of_week and (b.schedule_date is None or a_date >= b.schedule_date)
        if a_kind == "recurring" and b.schedule_kind == "dated" and b.schedule_date is not None:
            return b.schedule_date.weekday() == a_dow and (a_date is None or b.schedule_date >= a_date)
        return False

    def list_schedules(self, classroom_id: str | None = None) -> list[dict[str, Any]]:
        with Session(self.engine) as db:
            rooms = {r.id: r.room_code for r in db.scalars(select(Classroom))}
            stmt = select(TimetableSchedule).order_by(TimetableSchedule.created_at.desc())
            if classroom_id:
                stmt = stmt.where(TimetableSchedule.classroom_id == _uuid(classroom_id))
            rows = list(db.scalars(stmt))
            return [_schedule_dict(r, rooms.get(r.classroom_id)) for r in rows]

    def create_schedule(
        self,
        *,
        classroom_id: str,
        subject: str,
        assigned_faculty: str,
        schedule_kind: str,
        start_time: str,
        end_time: str,
        timezone_name: str = "Asia/Kolkata",
        schedule_date: str | None = None,
        day_of_week: int | None = None,
        effective_from: str | None = None,
    ) -> dict[str, Any]:
        subj = (subject or "").strip()
        faculty = (assigned_faculty or "").strip()
        if not subj or not faculty:
            raise ValueError("Subject and assigned faculty are required.")
        st = _parse_hhmm(start_time, "Start time")
        et = _parse_hhmm(end_time, "End time")
        if et <= st:
            raise ValueError("End time must be after start time.")
        _zone(timezone_name)
        kind = (schedule_kind or "dated").strip().lower()
        if kind not in {"dated", "recurring"}:
            raise ValueError("schedule_kind must be 'dated' or 'recurring'.")
        if effective_from and kind != "recurring":
            raise ValueError("An effective date applies to a recurring schedule")
        parsed_date = date.fromisoformat(schedule_date) if (kind == "dated" and schedule_date) else (
            date.fromisoformat(effective_from) if effective_from else None
        )
        if kind == "dated" and parsed_date is None:
            raise ValueError("schedule_date is required for dated lectures.")
        if kind == "recurring":
            if day_of_week is None or not (0 <= int(day_of_week) <= 6):
                raise ValueError("day_of_week (0=Mon..6=Sun) is required for recurring lectures.")
            day_of_week = int(day_of_week)
        else:
            day_of_week = None

        cid = _uuid(classroom_id)
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            room = db.get(Classroom, cid, with_for_update=True)
            if not room:
                raise KeyError(classroom_id)
            existing = list(db.scalars(select(TimetableSchedule).where(TimetableSchedule.classroom_id == cid)))
            for ex in existing:
                if (kind == ex.schedule_kind == "recurring" and parsed_date is not None and parsed_date != ex.schedule_date
                        and self._slot(ex) == (cid, day_of_week, start_time, end_time, timezone_name)):
                    materialized = db.scalar(select(LectureOccurrence.id).where(
                        LectureOccurrence.schedule_id == ex.id, LectureOccurrence.occurrence_date >= parsed_date,
                    ).limit(1))
                    if materialized is not None:
                        raise ValueError("An affected occurrence is already materialized. Update its assignment first.")
                    continue
                if self._schedules_conflict(kind, parsed_date, day_of_week, start_time, end_time, ex):
                    raise ValueError(f"Overlapping lecture in classroom {room.room_code} ({ex.subject} {ex.start_time}–{ex.end_time}).")

            sched = TimetableSchedule(
                classroom_id=cid,
                subject=subj,
                assigned_faculty=faculty,
                schedule_kind=kind,
                schedule_date=parsed_date,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                timezone=timezone_name,
            )
            db.add(sched)
            db.flush()

            occ_out = None
            if kind == "dated" and parsed_date is not None:
                occ_start, occ_end = _occurrence_bounds(parsed_date, start_time, end_time, timezone_name)
                overlap_occ = db.scalar(
                    select(LectureOccurrence).where(
                        LectureOccurrence.classroom_id == cid,
                        LectureOccurrence.scheduled_end_at > occ_start,
                        LectureOccurrence.scheduled_start_at < occ_end,
                    )
                )
                if overlap_occ:
                    raise ValueError(f"Overlapping lecture occurrence in classroom {room.room_code}.")
                occ = LectureOccurrence(
                    schedule_id=sched.id,
                    classroom_id=cid,
                    subject=subj,
                    assigned_faculty=faculty,
                    occurrence_date=parsed_date,
                    timezone=timezone_name,
                    scheduled_start_at=occ_start,
                    scheduled_end_at=occ_end,
                )
                db.add(occ)
                db.flush()
                occ_out = _occurrence_dict(occ, room.room_code, room.department)

            db.refresh(sched)
            out = _schedule_dict(sched, room.room_code)
            if occ_out:
                out["occurrence"] = occ_out
            return out

    def delete_schedule(self, schedule_id: str) -> None:
        with Session(self.engine) as db, db.begin():
            row = db.get(TimetableSchedule, _uuid(schedule_id))
            if not row:
                raise KeyError(schedule_id)
            db.delete(row)

    def list_occurrences(self, classroom_id: str | None = None) -> list[dict[str, Any]]:
        with Session(self.engine) as db:
            rooms = {r.id: (r.room_code, r.department) for r in db.scalars(select(Classroom))}
            stmt = select(LectureOccurrence).order_by(LectureOccurrence.scheduled_start_at.desc())
            if classroom_id:
                stmt = stmt.where(LectureOccurrence.classroom_id == _uuid(classroom_id))
            rows = list(db.scalars(stmt))
            return [_occurrence_dict(r, *rooms.get(r.classroom_id, (None, None))) for r in rows]

    def get_occurrence_with_classroom(self, occurrence_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        with Session(self.engine) as db:
            occ = db.get(LectureOccurrence, _uuid(occurrence_id))
            if not occ:
                return None
            room = db.get(Classroom, occ.classroom_id)
            if not room:
                return None
            return _occurrence_dict(occ, room.room_code, room.department), _classroom_dict(room)

    def create_occurrence_from_schedule(self, schedule_id: str, occurrence_date: str) -> dict[str, Any]:
        occ_date = date.fromisoformat(occurrence_date)
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            sched = db.get(TimetableSchedule, _uuid(schedule_id), with_for_update=True)
            if not sched:
                raise KeyError(schedule_id)
            room = db.get(Classroom, sched.classroom_id, with_for_update=True)
            if not room:
                raise KeyError(str(sched.classroom_id))
            if sched.schedule_kind == "recurring" and sched.day_of_week is not None and occ_date.weekday() != sched.day_of_week:
                raise ValueError("Selected date does not match the recurring schedule's day of week.")
            existing = db.scalar(select(LectureOccurrence).where(
                LectureOccurrence.schedule_id == sched.id, LectureOccurrence.occurrence_date == occ_date,
            ))
            if existing:
                return _occurrence_dict(existing, room.room_code, room.department)
            if occ_date in self.closed_dates():
                raise ValueError("The institution is closed on the selected date")
            if sched.schedule_kind == "recurring":
                latest = db.scalar(select(TimetableSchedule.id).where(
                    TimetableSchedule.schedule_kind == "recurring",
                    TimetableSchedule.classroom_id == sched.classroom_id,
                    TimetableSchedule.day_of_week == sched.day_of_week,
                    TimetableSchedule.start_time == sched.start_time,
                    TimetableSchedule.end_time == sched.end_time,
                    TimetableSchedule.timezone == sched.timezone,
                    or_(TimetableSchedule.schedule_date.is_(None), TimetableSchedule.schedule_date <= occ_date),
                ).order_by(TimetableSchedule.schedule_date.desc().nulls_last()).limit(1))
                if latest != sched.id:
                    raise ValueError("Select the recurring schedule revision effective on this date")
            occ_start, occ_end = _occurrence_bounds(occ_date, sched.start_time, sched.end_time, sched.timezone)
            overlap_occ = db.scalar(
                select(LectureOccurrence).where(
                    LectureOccurrence.classroom_id == sched.classroom_id,
                    LectureOccurrence.scheduled_end_at > occ_start,
                    LectureOccurrence.scheduled_start_at < occ_end,
                )
            )
            if overlap_occ:
                raise ValueError(f"Overlapping lecture occurrence in classroom {room.room_code}.")
            occ = LectureOccurrence(
                schedule_id=sched.id,
                classroom_id=sched.classroom_id,
                subject=sched.subject,
                assigned_faculty=sched.assigned_faculty,
                occurrence_date=occ_date,
                timezone=sched.timezone,
                scheduled_start_at=occ_start,
                scheduled_end_at=occ_end,
            )
            db.add(occ)
            db.flush()
            db.refresh(occ)
            return _occurrence_dict(occ, room.room_code, room.department)

    def materialize_due_recurring(self, now: datetime) -> None:
        """Materialize a recurring period on its institutional date once it becomes due."""
        closed = self.closed_dates()
        with Session(self.engine) as db:
            schedules = db.scalars(select(TimetableSchedule).where(TimetableSchedule.schedule_kind == "recurring"))
            due: dict[tuple, tuple[date, str, date]] = {}
            for schedule in schedules:
                day = now.astimezone(_zone(schedule.timezone)).date()
                effective = schedule.schedule_date or date.min
                if day.weekday() != schedule.day_of_week or day in closed or effective > day:
                    continue
                start, end = _occurrence_bounds(day, schedule.start_time, schedule.end_time, schedule.timezone)
                if start <= now < end:
                    slot = self._slot(schedule)
                    previous = due.get(slot)
                    if previous is None or effective > previous[0]:
                        due[slot] = effective, str(schedule.id), day
        for _, schedule_id, day in due.values():
            try:
                self.create_occurrence_from_schedule(schedule_id, day.isoformat())
            except (KeyError, ValueError) as exc:
                from .pipeline_errors import log_failure
                log_failure(schedule_id, "schedule_materialization", exc)

    def delete_occurrence(self, occurrence_id: str) -> None:
        with Session(self.engine) as db, db.begin():
            row = db.get(LectureOccurrence, _uuid(occurrence_id))
            if not row:
                raise KeyError(occurrence_id)
            db.delete(row)

    def reschedule_assignment(
        self, occurrence_id: str, *, cancelled: bool, substitute: str | None, reason: str, actor: str,
    ) -> dict[str, Any]:
        with Session(self.engine) as db, db.begin():
            row = db.get(LectureOccurrence, _uuid(occurrence_id), with_for_update=True)
            if row is None:
                raise KeyError(occurrence_id)
            if row.scheduled_start_at <= datetime.now(timezone.utc) or row.lecture_status not in {"scheduled", "cancelled"}:
                raise ValueError("Changes are available only before the scheduled start")
            room = db.get(Classroom, row.classroom_id)
            before = {"status": row.lecture_status, "faculty": row.assigned_faculty}
            if cancelled:
                row.lecture_status = "cancelled"
            elif substitute:
                if row.lecture_status == "cancelled":
                    raise ValueError("A cancelled occurrence cannot be assigned a substitute")
                row.assigned_faculty = substitute
            else:
                raise ValueError("Choose cancellation or provide a substitute lecturer")
            after = {"status": row.lecture_status, "faculty": row.assigned_faculty}
            if before != after:
                db.add(SecurityAuditLog(
                    actor_admin_id=actor, action="occurrence_assignment", outcome="success",
                    resource_type="lecture_occurrence", resource_id=occurrence_id,
                    detail_json={"before": before, "after": after, "reason": reason},
                ))
            return _occurrence_dict(row, room.room_code if room else None, room.department if room else None)
