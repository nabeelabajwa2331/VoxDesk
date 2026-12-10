"""minutes: Starter/Pro/Professional plans, extra AI minutes, per-call minute billing

- plan enum gains STARTER and PROFESSIONAL (PRO stays: 500 minutes).
- payments say what they buy: a month of a plan, or extra minutes.
- calls record how their seconds were paid for (plan, extra, unbilled).
- minute_grants: the extra-minutes ledger (trial, purchases, admin adjustments).

Existing payments were all Pro months; existing finished calls are marked billed (history
is never charged); every business without a paid plan gets the one-time 10-minute trial.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-10
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of app/db/enums.py at this revision.
PURPOSE = ("PLAN", "MINUTES")
GRANT_KIND = ("TRIAL", "PURCHASE", "ADJUSTMENT")
TRIAL_SECONDS = 10 * 60


def upgrade() -> None:
    # New labels can't be used in the transaction that adds them, so add them on their own.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE plan ADD VALUE IF NOT EXISTS 'STARTER' BEFORE 'PRO'")
        op.execute("ALTER TYPE plan ADD VALUE IF NOT EXISTS 'PROFESSIONAL' AFTER 'PRO'")

    op.execute(f"CREATE TYPE payment_purpose AS ENUM ({', '.join(repr(v) for v in PURPOSE)})")
    op.execute(f"CREATE TYPE minute_grant_kind AS ENUM ({', '.join(repr(v) for v in GRANT_KIND)})")
    plan_type = postgresql.ENUM(name="plan", create_type=False)

    # --- payments: what each payment buys
    op.add_column(
        "payments",
        sa.Column("purpose", postgresql.ENUM(*PURPOSE, name="payment_purpose", create_type=False), server_default="PLAN", nullable=False),
    )
    op.add_column("payments", sa.Column("plan", plan_type, nullable=True))
    op.add_column("payments", sa.Column("minutes", sa.Integer(), nullable=True))
    op.execute("UPDATE payments SET plan = 'PRO' WHERE purpose = 'PLAN'")  # before 0007 every payment was a Pro month
    op.create_check_constraint(
        op.f("ck_payments_purpose_matches_item"),
        "payments",
        "(purpose = 'PLAN' AND plan IS NOT NULL AND plan <> 'FREE' AND minutes IS NULL)"
        " OR (purpose = 'MINUTES' AND plan IS NULL AND minutes > 0)",
    )

    # --- calls: how each call's seconds were paid for
    for column in ("plan_seconds", "extra_seconds", "unbilled_seconds"):
        op.add_column("calls", sa.Column(column, sa.Integer(), server_default=sa.text("0"), nullable=False))
    op.add_column("calls", sa.Column("billed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_calls_billed_seconds_nonneg"), "calls", "plan_seconds >= 0 AND extra_seconds >= 0 AND unbilled_seconds >= 0"
    )
    op.execute("UPDATE calls SET billed_at = COALESCE(ended_at, now()) WHERE outcome <> 'IN_PROGRESS'")

    # --- minute_grants: the extra-minutes ledger
    op.create_table(
        "minute_grants",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("kind", postgresql.ENUM(*GRANT_KIND, name="minute_grant_kind", create_type=False), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.UUID(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("seconds <> 0", name=op.f("ck_minute_grants_seconds_nonzero")),
        sa.CheckConstraint("kind = 'ADJUSTMENT' OR seconds > 0", name=op.f("ck_minute_grants_only_adjustments_negative")),
        sa.CheckConstraint("(kind = 'PURCHASE') = (payment_id IS NOT NULL)", name=op.f("ck_minute_grants_purchase_has_payment")),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_minute_grants_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], name=op.f("fk_minute_grants_payment_id_payments")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_minute_grants")),
        sa.UniqueConstraint("payment_id", name=op.f("uq_minute_grants_payment_id")),
    )
    op.create_index(op.f("ix_minute_grants_business_id"), "minute_grants", ["business_id"])
    op.create_index(
        "uq_minute_grants_trial_business_id", "minute_grants", ["business_id"], unique=True, postgresql_where=sa.text("kind = 'TRIAL'")
    )
    op.execute(
        f"""
        INSERT INTO minute_grants (business_id, kind, seconds, note)
        SELECT b.id, 'TRIAL', {TRIAL_SECONDS}, 'Free trial'
          FROM businesses b
         WHERE NOT EXISTS (SELECT 1 FROM subscriptions s WHERE s.business_id = b.id AND s.plan <> 'FREE')
        """
    )


def downgrade() -> None:
    # Labels can't be removed from an enum: STARTER and PROFESSIONAL stay in `plan`.
    # Fails while a subscription is on them; move those to PRO or FREE first.
    op.drop_index("uq_minute_grants_trial_business_id", table_name="minute_grants")
    op.drop_index(op.f("ix_minute_grants_business_id"), table_name="minute_grants")
    op.drop_table("minute_grants")
    op.drop_constraint(op.f("ck_calls_billed_seconds_nonneg"), "calls", type_="check")
    for column in ("billed_at", "unbilled_seconds", "extra_seconds", "plan_seconds"):
        op.drop_column("calls", column)
    op.drop_constraint(op.f("ck_payments_purpose_matches_item"), "payments", type_="check")
    for column in ("minutes", "plan", "purpose"):
        op.drop_column("payments", column)
    op.execute("DROP TYPE minute_grant_kind")
    op.execute("DROP TYPE payment_purpose")
