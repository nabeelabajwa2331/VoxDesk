"""Business activity feed and per-member notifications."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import enums
from app.db.base import Base, CreatedAt, UUIDPk
from app.db.enums import ActivityActor, ActivityKind


class ActivityEvent(UUIDPk, CreatedAt, Base):
    """Append-only feed on the owner/reception overview. actorName is joined from users."""

    __tablename__ = "activity_events"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    kind: Mapped[ActivityKind] = mapped_column(enums.activity_kind)
    actor: Mapped[ActivityActor] = mapped_column(enums.activity_actor)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    summary: Mapped[str] = mapped_column(Text)  # display text, kept even if records change later
    appointment_id: Mapped[uuid.UUID | None]
    customer_id: Mapped[uuid.UUID | None]

    __table_args__ = (
        ForeignKeyConstraint(["appointment_id", "business_id"], ["appointments.id", "appointments.business_id"]),
        ForeignKeyConstraint(["customer_id", "business_id"], ["customers.id", "customers.business_id"]),
        Index(None, "business_id", "created_at"),
    )


class Notification(UUIDPk, CreatedAt, Base):
    """The bell. Belongs to one membership (a user within one business)."""

    __tablename__ = "notifications"

    membership_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("business_memberships.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    href: Mapped[str | None] = mapped_column(String(255))
    read_at: Mapped[datetime | None]

    __table_args__ = (
        Index(None, "membership_id", "created_at"),
        Index("ix_notifications_unread_membership_id", "membership_id", postgresql_where=text("read_at IS NULL")),
    )
