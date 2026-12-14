"""SQLAlchemy 2.x models for the minimal Studio application schema."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey,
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
    __table_args__ = (CheckConstraint("file_size_bytes >= 0", name="ck_outputs_file_size_nonnegative"),)
