"""Add lecture punctuality status columns and idempotent lecture_events table."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("lecture_occurrences", sa.Column("lecture_status", sa.String(32), nullable=False, server_default="scheduled"))
    op.add_column("lecture_occurrences", sa.Column("first_observed_at", sa.DateTime(timezone=True)))
    op.add_column("lecture_occurrences", sa.Column("role_confirmed_at", sa.DateTime(timezone=True)))
    op.add_column("lecture_occurrences", sa.Column("subsequent_arrival_at", sa.DateTime(timezone=True)))
    op.add_column("lecture_occurrences", sa.Column("delay_seconds", sa.Float()))
    op.add_column("lecture_occurrences", sa.Column("provisional_review_required", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("lecture_occurrences", sa.Column("status_summary", postgresql.JSONB()))

    op.create_table(
        "lecture_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("lecture_occurrence_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("lecture_occurrences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("analysis_sessions.id", ondelete="SET NULL")),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("delay_seconds", sa.Float()),
        sa.Column("detail", sa.Text()),
        sa.Column("metadata_json", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("lecture_occurrence_id", "event_type", name="uq_lecture_events_occ_type"),
    )
    op.create_index("ix_lecture_events_lecture_occurrence_id", "lecture_events", ["lecture_occurrence_id"])


def downgrade():
    op.drop_table("lecture_events")
    op.drop_column("lecture_occurrences", "status_summary")
    op.drop_column("lecture_occurrences", "provisional_review_required")
    op.drop_column("lecture_occurrences", "delay_seconds")
    op.drop_column("lecture_occurrences", "subsequent_arrival_at")
    op.drop_column("lecture_occurrences", "role_confirmed_at")
    op.drop_column("lecture_occurrences", "first_observed_at")
    op.drop_column("lecture_occurrences", "lecture_status")
