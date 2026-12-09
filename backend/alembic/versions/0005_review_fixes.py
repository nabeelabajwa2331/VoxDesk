"""review fixes: bookable owners/receptionists, updated_at trigger, idempotency request hash

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Every table with an updated_at column at this revision.
UPDATED_AT_TABLES = (
    "businesses",
    "users",
    "business_integrations",
    "customers",
    "receptionist_configs",
    "receptionist_faqs",
    "services",
    "staff",
    "subscriptions",
    "appointments",
    "business_memberships",
    "notification_preferences",
    # added on the backend-api branch (0002 payments, 0004 calls)
    "payments",
    "calls",
)


def upgrade() -> None:
    # 1. Any role may be linked to a bookable staff row (an owner who also cuts hair);
    #    only STAFF *must* be linked.
    op.drop_constraint(op.f("ck_business_memberships_staff_link_matches_role"), "business_memberships", type_="check")
    op.create_check_constraint(
        op.f("ck_business_memberships_staff_role_requires_staff_link"),
        "business_memberships",
        "role <> 'STAFF' OR staff_id IS NOT NULL",
    )

    # 2. updated_at is maintained by the database, so raw SQL and bulk updates bump it too.
    op.execute(
        """
        CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END
        $$
        """
    )
    for table in UPDATED_AT_TABLES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    # 3. Fingerprint of the request body, so reusing a key with a different body is rejected
    #    instead of silently returning the first result. Existing keys get a placeholder that
    #    no real SHA-256 hex digest can equal.
    op.add_column(
        "idempotency_keys",
        sa.Column("request_hash", sa.CHAR(length=64), server_default="-" * 64, nullable=False),
    )
    op.alter_column("idempotency_keys", "request_hash", server_default=None)


def downgrade() -> None:
    op.drop_column("idempotency_keys", "request_hash")

    for table in UPDATED_AT_TABLES:
        op.execute(f"DROP TRIGGER trg_{table}_updated_at ON {table}")
    op.execute("DROP FUNCTION set_updated_at()")

    # Fails if an OWNER/RECEPTIONIST is linked to a staff row; unlink them first.
    op.drop_constraint(op.f("ck_business_memberships_staff_role_requires_staff_link"), "business_memberships", type_="check")
    op.create_check_constraint(
        op.f("ck_business_memberships_staff_link_matches_role"),
        "business_memberships",
        "(role = 'STAFF') = (staff_id IS NOT NULL)",
    )
