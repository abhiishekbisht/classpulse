"""SQLAlchemy 2.x models for the minimal Studio application schema."""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey,
                        Index, Integer, String, Text, UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    source_fps: Mapped[float | None] = mapped_column(Float)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="awaiting_validation")
    validation_data: Mapped[dict | None] = mapped_column(JSONB)
    source_category: Mapped[str] = mapped_column(String(48), nullable=False, default="institutional_pending")
    ingestion_source: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    sessions: Mapped[list["AnalysisSession"]] = relationship(back_populates="recording")
    __table_args__ = (CheckConstraint("file_size_bytes >= 0", name="ck_recordings_file_size_nonnegative"),)


class AnalysisSession(Base):
    __tablename__ = "analysis_sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recording_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("recordings.id", ondelete="SET NULL"), index=True)
    classroom_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("classrooms.id", ondelete="SET NULL"), index=True)
    lecture_occurrence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("lecture_occurrences.id", ondelete="SET NULL"), index=True)
    recording_offset_seconds: Mapped[float | None] = mapped_column(Float)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, default="upload")
    lifecycle_status: Mapped[str] = mapped_column(String(24), nullable=False, default="CREATED", index=True)
    model_profile: Mapped[str] = mapped_column(String(80), nullable=False, default="hybrid_g")
    analysis_progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    recording: Mapped[Recording | None] = relationship(back_populates="sessions")
    observations: Mapped[list["Observation"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    outputs: Mapped[list["AnalysisOutput"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class Observation(Base):
    __tablename__ = "observations"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    analysis_session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False)
    source_frame_index: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_timestamp_seconds: Mapped[float | None] = mapped_column(Float)
    track_id: Mapped[str | None] = mapped_column(String(96))
    bbox_x1: Mapped[float | None] = mapped_column(Float)
    bbox_y1: Mapped[float | None] = mapped_column(Float)
    bbox_x2: Mapped[float | None] = mapped_column(Float)
    bbox_y2: Mapped[float | None] = mapped_column(Float)
    detector_confidence: Mapped[float | None] = mapped_column(Float)
    teaching_role_state: Mapped[str | None] = mapped_column(String(48))
    heuristic_evidence: Mapped[dict | None] = mapped_column(JSONB)
    observation_type: Mapped[str] = mapped_column(String(48), nullable=False, default="sampled_frame")
    elapsed_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    detections: Mapped[list | None] = mapped_column(JSONB)
    teacher_present: Mapped[str | None] = mapped_column(String(16))
    confidence_percent: Mapped[float | None] = mapped_column(Float)
    confidence_color: Mapped[str | None] = mapped_column(String(24))
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    role_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    observation_state: Mapped[str | None] = mapped_column(String(48))
    camera_health: Mapped[str | None] = mapped_column(String(32))
    session: Mapped[AnalysisSession] = relationship(back_populates="observations")
    __table_args__ = (UniqueConstraint("analysis_session_id", "source_frame_index", name="uq_observations_session_frame"),
                      Index("ix_observations_session_source_ts", "analysis_session_id", "source_timestamp_seconds"),
                      Index("ix_observations_session_elapsed", "analysis_session_id", "elapsed_seconds"),)


class AnalysisOutput(Base):
    __tablename__ = "analysis_outputs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    output_type: Mapped[str] = mapped_column(String(48), nullable=False)
    local_file_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    session: Mapped[AnalysisSession] = relationship(back_populates="outputs")


class Classroom(Base):
    __tablename__ = "classrooms"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    camera_label: Mapped[str | None] = mapped_column(String(120))
    camera_stream_url: Mapped[str | None] = mapped_column(Text)
    camera_credential_ref: Mapped[str | None] = mapped_column(String(96))
    calibration_json: Mapped[dict | None] = mapped_column(JSONB)
    calibration_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    schedules: Mapped[list["TimetableSchedule"]] = relationship(back_populates="classroom", cascade="all, delete-orphan")
    occurrences: Mapped[list["LectureOccurrence"]] = relationship(back_populates="classroom", cascade="all, delete-orphan")


class TimetableSchedule(Base):
    __tablename__ = "timetable_schedules"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    classroom_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    assigned_faculty: Mapped[str] = mapped_column(String(160), nullable=False)
    schedule_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="dated")
    schedule_date: Mapped[date | None] = mapped_column(Date)
    day_of_week: Mapped[int | None] = mapped_column(Integer)
    start_time: Mapped[str] = mapped_column(String(8), nullable=False)
    end_time: Mapped[str] = mapped_column(String(8), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    classroom: Mapped[Classroom] = relationship(back_populates="schedules")


class LectureOccurrence(Base):
    __tablename__ = "lecture_occurrences"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("timetable_schedules.id", ondelete="SET NULL"), index=True)
    classroom_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    assigned_faculty: Mapped[str] = mapped_column(String(160), nullable=False)
    occurrence_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    scheduled_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lecture_status: Mapped[str] = mapped_column(String(32), nullable=False, default="scheduled")
    first_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    role_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subsequent_arrival_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delay_seconds: Mapped[float | None] = mapped_column(Float)
    present_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    absent_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    uncertain_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    no_data_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    presence_ratio: Mapped[float | None] = mapped_column(Float)
    presence_ratio_upper: Mapped[float | None] = mapped_column(Float)
    criterion_75_status: Mapped[str | None] = mapped_column(String(24))
    early_end_status: Mapped[str | None] = mapped_column(String(32))
    final_departure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provisional_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status_summary: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    classroom: Mapped[Classroom] = relationship(back_populates="occurrences")
    events: Mapped[list["LectureEvent"]] = relationship(back_populates="occurrence", cascade="all, delete-orphan")


class LectureEvent(Base):
    __tablename__ = "lecture_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lecture_occurrence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("lecture_occurrences.id", ondelete="CASCADE"), nullable=False, index=True)
    analysis_session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("analysis_sessions.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    event_key: Mapped[str] = mapped_column(String(96), nullable=False, default="")
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delay_seconds: Mapped[float | None] = mapped_column(Float)
    detail: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    occurrence: Mapped[LectureOccurrence] = relationship(back_populates="events")
    __table_args__ = (UniqueConstraint("lecture_occurrence_id", "event_key", name="uq_lecture_events_occ_key"),)


class ExceptionReport(Base):
    __tablename__ = "exception_reports"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lecture_occurrence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("lecture_occurrences.id", ondelete="CASCADE"), nullable=False, index=True)
    classroom_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("classrooms.id", ondelete="SET NULL"), index=True)
    report_key: Mapped[str] = mapped_column(String(96), nullable=False)
    report_type: Mapped[str] = mapped_column(String(64), nullable=False)
    violation_code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    room_code: Mapped[str] = mapped_column(String(64), nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    assigned_faculty: Mapped[str] = mapped_column(String(160), nullable=False)
    scheduled_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    return_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    presence_ratio: Mapped[float | None] = mapped_column(Float)
    presence_ratio_upper: Mapped[float | None] = mapped_column(Float)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_review", index=True)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence_json: Mapped[dict | None] = mapped_column(JSONB)
    payload_json: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (UniqueConstraint("lecture_occurrence_id", "report_key", name="uq_exception_reports_occ_key"),)


class AdminUser(Base):
    __tablename__ = "admin_users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    admin_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="admin")
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mfa_secret_enc: Mapped[str | None] = mapped_column(Text)
    recovery_codes_json: Mapped[list | None] = mapped_column(JSONB)
    last_otp_timestep: Mapped[int | None] = mapped_column(BigInteger)
    failed_mfa_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mfa_locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    admin_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recent_auth_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SecurityAuditLog(Base):
    __tablename__ = "security_audit_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_admin_id: Mapped[str | None] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(48))
    resource_id: Mapped[str | None] = mapped_column(String(96))
    detail_json: Mapped[dict | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
