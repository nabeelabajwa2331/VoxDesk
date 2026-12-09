"""signup and invitations: email verification, email tokens, receptionist invitations

- users.email_verified_at (existing users are marked verified so nobody is locked out)
- email_tokens: single-use links (confirm email; later password reset)
- staff_invitations: role column, staff_id optional (receptionists have no staff row),
  name / last_sent_at, FK to businesses, one live invitation per (business, email)

No existing row is deleted; the only update marks existing users as verified.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_ROLE = postgresql.ENUM("OWNER", "RECEPTIONIST", "STAFF", name="user_role", create_type=False)


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    # Accounts that exist today were created by an admin; treat them as verified.
    op.execute("UPDATE users SET email_verified_at = created_at WHERE email_verified_at IS NULL")

    op.create_table(
        "email_tokens",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("purpose IN ('VERIFY_EMAIL', 'RESET_PASSWORD')", name=op.f("ck_email_tokens_purpose_known")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_email_tokens_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_email_tokens_token_hash")),
    )
    op.create_index(op.f("ix_email_tokens_user_id"), "email_tokens", ["user_id"])

    op.add_column("staff_invitations", sa.Column("role", USER_ROLE, server_default="STAFF", nullable=False))
    op.add_column("staff_invitations", sa.Column("name", sa.String(length=120), nullable=True))
    op.add_column("staff_invitations", sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.alter_column("staff_invitations", "staff_id", existing_type=sa.UUID(), nullable=True)
    op.create_foreign_key(
        op.f("fk_staff_invitations_business_id_businesses"), "staff_invitations", "businesses", ["business_id"], ["id"], ondelete="CASCADE"
    )
    op.create_check_constraint(op.f("ck_staff_invitations_invitable_role"), "staff_invitations", "role IN ('STAFF', 'RECEPTIONIST')")
    op.create_check_constraint(
        op.f("ck_staff_invitations_staff_link_matches_role"), "staff_invitations", "(role = 'STAFF') = (staff_id IS NOT NULL)"
    )
    op.create_index(
        "uq_staff_invitations_live_business_id_email",
        "staff_invitations",
        ["business_id", "email"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )


def downgrade() -> None:
    # Receptionist invitations have no staff row and can't exist in the 0002 shape.
    op.execute("DELETE FROM staff_invitations WHERE staff_id IS NULL")
    op.drop_index("uq_staff_invitations_live_business_id_email", table_name="staff_invitations")
    op.drop_constraint(op.f("ck_staff_invitations_staff_link_matches_role"), "staff_invitations", type_="check")
    op.drop_constraint(op.f("ck_staff_invitations_invitable_role"), "staff_invitations", type_="check")
    op.drop_constraint(op.f("fk_staff_invitations_business_id_businesses"), "staff_invitations", type_="foreignkey")
    op.alter_column("staff_invitations", "staff_id", existing_type=sa.UUID(), nullable=False)
    op.drop_column("staff_invitations", "last_sent_at")
    op.drop_column("staff_invitations", "name")
    op.drop_column("staff_invitations", "role")
    op.drop_index(op.f("ix_email_tokens_user_id"), table_name="email_tokens")
    op.drop_table("email_tokens")
    op.drop_column("users", "email_verified_at")
