"""Add presence/departure metrics, event_key idempotency, and camera_credential_ref."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("classrooms", sa.Column("camera_credential_ref", sa.String(96)))

    op.add_column("lecture_occurrences", sa.Column("present_seconds", sa.Float(), nullable=False, server_default="0"))
    op.add_column("lecture_occurrences", sa.Column("absent_seconds", sa.Float(), nullable=False, server_default="0"))
    op.add_column("lecture_occurrences", sa.Column("uncertain_seconds", sa.Float(), nullable=False, server_default="0"))
    op.add_column("lecture_occurrences", sa.Column("no_data_seconds", sa.Float(), nullable=False, server_default="0"))
    op.add_column("lecture_occurrences", sa.Column("presence_ratio", sa.Float()))
    op.add_column("lecture_occurrences", sa.Column("presence_ratio_upper", sa.Float()))
    op.add_column("lecture_occurrences", sa.Column("criterion_75_status", sa.String(24)))
    op.add_column("lecture_occurrences", sa.Column("early_end_status", sa.String(32)))
    op.add_column("lecture_occurrences", sa.Column("final_departure_at", sa.DateTime(timezone=True)))

    op.add_column("lecture_events", sa.Column("event_key", sa.String(96), nullable=False, server_default=""))
    op.execute("UPDATE lecture_events SET event_key = event_type WHERE event_key = ''")
    op.drop_constraint("uq_lecture_events_occ_type", "lecture_events", type_="unique")
    op.create_unique_constraint("uq_lecture_events_occ_key", "lecture_events", ["lecture_occurrence_id", "event_key"])


def downgrade():
    op.drop_constraint("uq_lecture_events_occ_key", "lecture_events", type_="unique")
    op.create_unique_constraint("uq_lecture_events_occ_type", "lecture_events", ["lecture_occurrence_id", "event_type"])
    op.drop_column("lecture_events", "event_key")

    op.drop_column("lecture_occurrences", "final_departure_at")
    op.drop_column("lecture_occurrences", "early_end_status")
    op.drop_column("lecture_occurrences", "criterion_75_status")
    op.drop_column("lecture_occurrences", "presence_ratio_upper")
    op.drop_column("lecture_occurrences", "presence_ratio")
    op.drop_column("lecture_occurrences", "no_data_seconds")
    op.drop_column("lecture_occurrences", "uncertain_seconds")
    op.drop_column("lecture_occurrences", "absent_seconds")
    op.drop_column("lecture_occurrences", "present_seconds")

    op.drop_column("classrooms", "camera_credential_ref")
