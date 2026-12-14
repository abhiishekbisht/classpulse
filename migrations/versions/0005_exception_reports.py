"""Add exception_reports table for automatic lecture exception reporting."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "exception_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("lecture_occurrence_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("lecture_occurrences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("classroom_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("classrooms.id", ondelete="SET NULL")),
        sa.Column("report_key", sa.String(96), nullable=False),
        sa.Column("report_type", sa.String(64), nullable=False),
        sa.Column("violation_code", sa.String(48), nullable=False),
        sa.Column("room_code", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("assigned_faculty", sa.String(160), nullable=False),
        sa.Column("scheduled_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("return_at", sa.DateTime(timezone=True)),
        sa.Column("presence_ratio", sa.Float()),
        sa.Column("presence_ratio_upper", sa.Float()),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="pending_review"),
        sa.Column("review_note", sa.Text()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("evidence_json", postgresql.JSONB()),
        sa.Column("payload_json", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("lecture_occurrence_id", "report_key", name="uq_exception_reports_occ_key"),
    )
    op.create_index("ix_exception_reports_lecture_occurrence_id", "exception_reports", ["lecture_occurrence_id"])
    op.create_index("ix_exception_reports_violation_code", "exception_reports", ["violation_code"])
    op.create_index("ix_exception_reports_review_status", "exception_reports", ["review_status"])


def downgrade():
    op.drop_table("exception_reports")
