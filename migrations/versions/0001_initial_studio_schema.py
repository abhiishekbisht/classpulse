"""Initial minimal PostgreSQL schema for ClassPulse Studio."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("recordings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False, unique=True),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Float()), sa.Column("width", sa.Integer()),
        sa.Column("height", sa.Integer()), sa.Column("source_fps", sa.Float()),
        sa.Column("validation_status", sa.String(32), nullable=False, server_default="awaiting_validation"),
        sa.Column("validation_data", postgresql.JSONB()),
        sa.Column("source_category", sa.String(48), nullable=False, server_default="institutional_pending"),
        sa.Column("ingestion_source", sa.String(32), nullable=False, server_default="uploaded"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("file_size_bytes >= 0", name="ck_recordings_file_size_nonnegative"))
    op.create_index("ix_recordings_checksum_sha256", "recordings", ["checksum_sha256"])
    op.create_table("analysis_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("recording_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("recordings.id", ondelete="SET NULL")),
        sa.Column("source_type", sa.String(16), nullable=False, server_default="upload"),
        sa.Column("lifecycle_status", sa.String(24), nullable=False, server_default="CREATED"),
        sa.Column("model_profile", sa.String(80), nullable=False, server_default="hybrid_g"),
        sa.Column("analysis_progress", sa.Float(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("error_message", sa.Text()), sa.Column("snapshot", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_analysis_sessions_recording_id", "analysis_sessions", ["recording_id"])
    op.create_index("ix_analysis_sessions_lifecycle_status", "analysis_sessions", ["lifecycle_status"])
    op.create_table("observations",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("analysis_session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_frame_index", sa.BigInteger(), nullable=False),
        sa.Column("source_timestamp_seconds", sa.Float()), sa.Column("track_id", sa.String(96)),
        sa.Column("bbox_x1", sa.Float()), sa.Column("bbox_y1", sa.Float()),
        sa.Column("bbox_x2", sa.Float()), sa.Column("bbox_y2", sa.Float()),
        sa.Column("detector_confidence", sa.Float()), sa.Column("teaching_role_state", sa.String(48)),
        sa.Column("heuristic_evidence", postgresql.JSONB()),
        sa.Column("observation_type", sa.String(48), nullable=False, server_default="sampled_frame"),
        sa.Column("elapsed_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("width", sa.Integer()), sa.Column("height", sa.Integer()),
        sa.Column("detections", postgresql.JSONB()), sa.Column("teacher_present", sa.String(16)),
        sa.Column("confidence_percent", sa.Float()), sa.Column("confidence_color", sa.String(24)),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("role_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("observation_state", sa.String(48)), sa.Column("camera_health", sa.String(32)),
        sa.UniqueConstraint("analysis_session_id", "source_frame_index", name="uq_observations_session_frame"))
    op.create_index("ix_observations_session_source_ts", "observations", ["analysis_session_id", "source_timestamp_seconds"])
    op.create_index("ix_observations_session_elapsed", "observations", ["analysis_session_id", "elapsed_seconds"])
    op.create_table("analysis_outputs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("analysis_session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("output_type", sa.String(48), nullable=False), sa.Column("local_file_path", sa.Text(), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("checksum_sha256", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("file_size_bytes >= 0", name="ck_outputs_file_size_nonnegative"))
    op.create_index("ix_analysis_outputs_analysis_session_id", "analysis_outputs", ["analysis_session_id"])


def downgrade():
    op.drop_table("analysis_outputs")
    op.drop_table("observations")
    op.drop_table("analysis_sessions")
    op.drop_table("recordings")
