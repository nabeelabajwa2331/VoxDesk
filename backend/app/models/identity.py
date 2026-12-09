"""Login identity, per-business membership/role, sessions and staff invitations."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import enums
from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.db.enums import NotifyChannel, UserRole
from app.models.staff import Staff
from app.models.tenancy import Business


class User(UUIDPk, Timestamps, Base):
    """A person who can sign in. Global: one email = one account, across businesses."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    last_login_at: Mapped[datetime | None]
    # Set when the person proved they own the address (sign-up confirmation link, or an
    # accepted email invitation). Owners who signed up can't sign in until it's set.
    email_verified_at: Mapped[datetime | None]

    memberships: Mapped[list["BusinessMembership"]] = relationship(back_populates="user")


class BusinessMembership(UUIDPk, Timestamps, Base):
    """A user's role in one business, optionally linked to the bookable staff row they work as.

    Contact details: users.email/phone are the login identity (one per person, across
    businesses). staff.email/phone are what the business shows and messages. When a linked
    member edits their own profile, the API updates both so they never drift.
    """

    __tablename__ = "business_memberships"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[UserRole] = mapped_column(enums.user_role)
    staff_id: Mapped[uuid.UUID | None]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))

    user: Mapped[User] = relationship(back_populates="memberships")
    business: Mapped[Business] = relationship()
    staff: Mapped[Staff | None] = relationship(
        primaryjoin="BusinessMembership.staff_id == Staff.id", foreign_keys="BusinessMembership.staff_id"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "user_id"),
        UniqueConstraint("staff_id"),
        UniqueConstraint("id", "business_id"),
        ForeignKeyConstraint(["staff_id", "business_id"], ["staff.id", "staff.business_id"]),
        # STAFF must be linked to a staff row; an OWNER or RECEPTIONIST *may* be (bookable owner).
        CheckConstraint("role <> 'STAFF' OR staff_id IS NOT NULL", name="staff_role_requires_staff_link"),
    )


class UserSession(UUIDPk, CreatedAt, Base):
    """Server-side session behind the cookie. Only the SHA-256 of the token is stored."""

    __tablename__ = "user_sessions"

    membership_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_memberships.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    expires_at: Mapped[datetime]
    last_seen_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)

    membership: Mapped[BusinessMembership] = relationship()


class StaffInvitation(UUIDPk, CreatedAt, Base):
    """Owner invites a receptionist or a staff member by email -> they open the link, set
    their own password (or confirm an existing account) and a membership is created.
    A STAFF invitation is tied to that business's staff row; a RECEPTIONIST one is not."""

    __tablename__ = "staff_invitations"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    role: Mapped[UserRole] = mapped_column(enums.user_role, server_default=UserRole.STAFF.value)
    staff_id: Mapped[uuid.UUID | None]
    email: Mapped[str] = mapped_column(CITEXT)
    name: Mapped[str | None] = mapped_column(String(120))
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime]
    last_sent_at: Mapped[datetime | None]
    accepted_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]

    __table_args__ = (
        ForeignKeyConstraint(["staff_id", "business_id"], ["staff.id", "staff.business_id"], ondelete="CASCADE"),
        CheckConstraint("accepted_at IS NULL OR revoked_at IS NULL", name="not_accepted_and_revoked"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        CheckConstraint("role IN ('STAFF', 'RECEPTIONIST')", name="invitable_role"),
        CheckConstraint("(role = 'STAFF') = (staff_id IS NOT NULL)", name="staff_link_matches_role"),
        # One live invitation per staff member; resending revokes the previous one.
        Index(
            "uq_staff_invitations_live_staff_id",
            "staff_id",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
        # One live invitation per person per business.
        Index(
            "uq_staff_invitations_live_business_id_email",
            "business_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )


EMAIL_TOKEN_PURPOSES = ("VERIFY_EMAIL", "RESET_PASSWORD")


class EmailToken(UUIDPk, CreatedAt, Base):
    """Single-use link sent by email (confirm address; later password reset). Only the
    SHA-256 of the token is stored."""

    __tablename__ = "email_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint(f"purpose IN ({', '.join(repr(p) for p in EMAIL_TOKEN_PURPOSES)})", name="purpose_known"),
    )


class NotificationPreference(Base):
    """A member's own override of the business notification defaults. No row = defaults."""

    __tablename__ = "notification_preferences"

    membership_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("business_memberships.id", ondelete="CASCADE"), primary_key=True
    )
    new_booking: Mapped[bool]
    cancellation: Mapped[bool]
    daily_summary: Mapped[bool]
    channel: Mapped[NotifyChannel] = mapped_column(enums.notify_channel)
    updated_at: Mapped[datetime] = mapped_column(server_default=text("now()"), server_onupdate=FetchedValue())
