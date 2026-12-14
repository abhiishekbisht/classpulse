"""Add classrooms, calibration, timetable schedules, and lecture occurrences."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "classrooms",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("room_code", sa.String(64), nullable=False, unique=True),
        sa.Column("department", sa.String(120), nullable=False),
        sa.Column("camera_label", sa.String(120)),
        sa.Column("camera_stream_url", sa.Text()),
        sa.Column("calibration_json", postgresql.JSONB()),
        sa.Column("calibration_updated_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "timetable_schedules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("classroom_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("assigned_faculty", sa.String(160), nullable=False),
        sa.Column("schedule_kind", sa.String(16), nullable=False, server_default="dated"),
        sa.Column("schedule_date", sa.Date()),
        sa.Column("day_of_week", sa.Integer()),
        sa.Column("start_time", sa.String(8), nullable=False),
        sa.Column("end_time", sa.String(8), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_timetable_schedules_classroom_id", "timetable_schedules", ["classroom_id"])

    op.create_table(
        "lecture_occurrences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("schedule_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("timetable_schedules.id", ondelete="SET NULL")),
        sa.Column("classroom_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("assigned_faculty", sa.String(160), nullable=False),
        sa.Column("occurrence_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("scheduled_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_lecture_occurrences_schedule_id", "lecture_occurrences", ["schedule_id"])
    op.create_index("ix_lecture_occurrences_classroom_id", "lecture_occurrences", ["classroom_id"])
    op.create_index("ix_lecture_occurrences_occurrence_date", "lecture_occurrences", ["occurrence_date"])

    op.add_column("analysis_sessions", sa.Column("classroom_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("classrooms.id", ondelete="SET NULL")))
    op.add_column("analysis_sessions", sa.Column("lecture_occurrence_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("lecture_occurrences.id", ondelete="SET NULL")))
    op.add_column("analysis_sessions", sa.Column("recording_offset_seconds", sa.Float()))
    op.create_index("ix_analysis_sessions_classroom_id", "analysis_sessions", ["classroom_id"])
    op.create_index("ix_analysis_sessions_lecture_occurrence_id", "analysis_sessions", ["lecture_occurrence_id"])


def downgrade():
    op.drop_index("ix_analysis_sessions_lecture_occurrence_id", table_name="analysis_sessions")
    op.drop_index("ix_analysis_sessions_classroom_id", table_name="analysis_sessions")
    op.drop_column("analysis_sessions", "recording_offset_seconds")
    op.drop_column("analysis_sessions", "lecture_occurrence_id")
    op.drop_column("analysis_sessions", "classroom_id")
    op.drop_table("lecture_occurrences")
    op.drop_table("timetable_schedules")
    op.drop_table("classrooms")
