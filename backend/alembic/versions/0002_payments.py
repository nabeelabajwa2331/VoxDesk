"""payments: payment history, provider webhook events, billing audit log, provider-neutral subscription columns

Additive only: creates two enum types and three tables, and adds nullable/defaulted
columns to `subscriptions`. No existing row or column is changed or removed.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of app/db/enums.py at this revision.
ENUMS: list[tuple[str, tuple[str, ...]]] = [
    ("payment_method", ("SAFEPAY_CARD", "SAFEPAY_RECURRING", "BANK_TRANSFER")),
    ("payment_status", ("CREATED", "PENDING_REVIEW", "SUCCEEDED", "FAILED", "REJECTED", "EXPIRED")),
]
METHOD = postgresql.ENUM(*ENUMS[0][1], name="payment_method", create_type=False)
STATUS = postgresql.ENUM(*ENUMS[1][1], name="payment_status", create_type=False)


def upgrade() -> None:
    for name, values in ENUMS:
        labels = ", ".join(f"'{v}'" for v in values)
        op.execute(f"CREATE TYPE {name} AS ENUM ({labels})")

    op.create_table(
        "payments",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("method", METHOD, nullable=False),
        sa.Column("status", STATUS, nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), server_default="PKR", nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_ref", sa.String(length=255), nullable=True),
        sa.Column("transaction_reference", sa.String(length=64), nullable=True),
        sa.Column("payer_name", sa.String(length=120), nullable=True),
        sa.Column("payer_bank", sa.String(length=120), nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("submitted_by_user_id", sa.UUID(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount_paisa > 0", name=op.f("ck_payments_amount_positive")),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name=op.f("ck_payments_currency_iso")),
        sa.CheckConstraint(
            "method <> 'BANK_TRANSFER' OR transaction_reference IS NOT NULL", name=op.f("ck_payments_bank_transfer_has_reference")
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], name=op.f("fk_payments_business_id_businesses")),
        sa.ForeignKeyConstraint(
            ["submitted_by_user_id"], ["users.id"], name=op.f("fk_payments_submitted_by_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
    )
    op.create_index(op.f("ix_payments_business_id_created_at"), "payments", ["business_id", "created_at"])
    op.create_index("uq_payments_method_provider_ref", "payments", ["method", "provider_ref"], unique=True)
    op.create_index(
        "uq_payments_open_bank_transfer_business_id",
        "payments",
        ["business_id"],
        unique=True,
        postgresql_where=sa.text("method = 'BANK_TRANSFER' AND status = 'PENDING_REVIEW'"),
    )
    op.create_index(
        "uq_payments_bank_transaction_reference",
        "payments",
        ["transaction_reference"],
        unique=True,
        postgresql_where=sa.text("method = 'BANK_TRANSFER' AND status <> 'REJECTED'"),
    )

    op.create_table(
        "payment_events",
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("provider", "event_id", name=op.f("pk_payment_events")),
    )

    op.create_table(
        "billing_audit_log",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("payment_id", sa.UUID(), nullable=True),
        sa.Column("actor", sa.String(length=20), nullable=False),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("actor_label", sa.String(length=120), nullable=True),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("actor IN ('OWNER', 'ADMIN', 'SYSTEM', 'SAFEPAY')", name=op.f("ck_billing_audit_log_actor_known")),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], name=op.f("fk_billing_audit_log_business_id_businesses")),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name=op.f("fk_billing_audit_log_payment_id_payments"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name=op.f("fk_billing_audit_log_actor_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_audit_log")),
    )
    op.create_index(op.f("ix_billing_audit_log_business_id_created_at"), "billing_audit_log", ["business_id", "created_at"])

    op.add_column("subscriptions", sa.Column("provider", METHOD, nullable=True))
    op.add_column("subscriptions", sa.Column("provider_subscription_ref", sa.String(length=255), nullable=True))
    op.add_column("subscriptions", sa.Column("auto_renew", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("subscriptions", sa.Column("renewal_reminder_sent_for", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(
        op.f("uq_subscriptions_provider_subscription_ref"), "subscriptions", ["provider_subscription_ref"]
    )


def downgrade() -> None:
    # Drops only what upgrade() created. Note: this deletes payment history recorded since 0002.
    op.drop_constraint(op.f("uq_subscriptions_provider_subscription_ref"), "subscriptions", type_="unique")
    op.drop_column("subscriptions", "renewal_reminder_sent_for")
    op.drop_column("subscriptions", "auto_renew")
    op.drop_column("subscriptions", "provider_subscription_ref")
    op.drop_column("subscriptions", "provider")
    op.drop_table("billing_audit_log")
    op.drop_table("payment_events")
    op.drop_table("payments")
    for name, _ in reversed(ENUMS):
        op.execute(f"DROP TYPE {name}")
