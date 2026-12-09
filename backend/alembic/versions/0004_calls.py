"""calls: conversations handled by the AI receptionist

Additive only: two enum types and the `calls` table.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of app/db/enums.py at this revision.
ENUMS: list[tuple[str, tuple[str, ...]]] = [
    ("call_mode", ("BROWSER_TEST", "PHONE")),
    ("call_outcome", ("IN_PROGRESS", "BOOKED", "CANCEL_REQUESTED", "CANCELLED", "MESSAGE", "TRANSFER_REQUESTED", "INFO", "ABANDONED")),
]


def upgrade() -> None:
    for name, values in ENUMS:
        labels = ", ".join(f"'{v}'" for v in values)
        op.execute(f"CREATE TYPE {name} AS ENUM ({labels})")

    op.create_table(
        "calls",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("mode", postgresql.ENUM(*ENUMS[0][1], name="call_mode", create_type=False), nullable=False),
        sa.Column("room_name", sa.String(length=120), nullable=False),
        sa.Column("started_by_user_id", sa.UUID(), nullable=True),
        sa.Column("caller_name", sa.String(length=120), nullable=True),
        sa.Column("caller_phone", sa.String(length=32), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "outcome",
            postgresql.ENUM(*ENUMS[1][1], name="call_outcome", create_type=False),
            server_default="IN_PROGRESS",
            nullable=False,
        ),
        sa.Column("appointment_id", sa.UUID(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("transcript", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("usage", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], name=op.f("fk_calls_business_id_businesses"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["started_by_user_id"], ["users.id"], name=op.f("fk_calls_started_by_user_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id"], ["appointments.id"], name=op.f("fk_calls_appointment_id_appointments"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calls")),
        sa.UniqueConstraint("room_name", name=op.f("uq_calls_room_name")),
    )
    op.create_index(op.f("ix_calls_business_id_created_at"), "calls", ["business_id", "created_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_calls_business_id_created_at"), table_name="calls")
    op.drop_table("calls")
    for name, _ in reversed(ENUMS):
        op.execute(f"DROP TYPE {name}")
