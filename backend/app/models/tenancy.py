"""Businesses (tenants) and their weekly opening hours."""

import uuid
from datetime import time

from sqlalchemy import CHAR, CheckConstraint, ForeignKey, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import enums
from app.db.base import Base, Timestamps, UUIDPk
from app.db.enums import DateFormat, NotifyChannel


class Business(UUIDPk, Timestamps, Base):
    """A tenant. `plan` lives in `subscriptions`, `receptionistActive` in `receptionist_configs`.

    Deleting a business is deliberately blocked while it has customers, staff, services or
    appointments (their foreign keys have no ON DELETE CASCADE). Business records are never
    removed by an ordinary request; closing an account must be an explicit purge job.
    """

    __tablename__ = "businesses"

    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(CITEXT)
    address: Mapped[str | None] = mapped_column(Text)
    time_zone: Mapped[str] = mapped_column(String(64), server_default="Asia/Karachi")
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="PKR")
    # ISO region used to read locally typed phone numbers (0300…, 042…) as E.164.
    default_country: Mapped[str] = mapped_column(CHAR(2), server_default="PK")
    locale: Mapped[str] = mapped_column(String(16), server_default="en-PK")
    date_format: Mapped[DateFormat] = mapped_column(enums.date_format, server_default=DateFormat.MEDIUM.value)

    # Cancellation policy (Business.cancellationPolicy). NULL notice = no minimum.
    cancel_notice_hours: Mapped[int | None]
    cancel_allow_retain: Mapped[bool] = mapped_column(server_default=text("true"))
    cancel_policy_note: Mapped[str] = mapped_column(Text, server_default="")

    # Business-wide notification defaults (Business.notifications).
    notify_new_booking: Mapped[bool] = mapped_column(server_default=text("true"))
    notify_cancellation: Mapped[bool] = mapped_column(server_default=text("true"))
    notify_daily_summary: Mapped[bool] = mapped_column(server_default=text("false"))
    notify_channel: Mapped[NotifyChannel] = mapped_column(enums.notify_channel, server_default=NotifyChannel.EMAIL.value)

    hours: Mapped[list["BusinessHours"]] = relationship(
        back_populates="business", cascade="all, delete-orphan", order_by="BusinessHours.weekday"
    )

    # trg_businesses_time_zone_* (migration 0003) also rejects unknown time zones.
    __table_args__ = (
        CheckConstraint(r"name ~ '\S'", name="name_not_blank"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint("default_country ~ '^[A-Z]{2}$'", name="default_country_iso"),
        CheckConstraint("cancel_notice_hours IS NULL OR cancel_notice_hours >= 0", name="cancel_notice_hours_nonneg"),
    )


class BusinessHours(Base):
    """One row per open weekday. A missing weekday means closed. 0 = Sunday."""

    __tablename__ = "business_hours"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    weekday: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    opens_at: Mapped[time]
    closes_at: Mapped[time]

    business: Mapped[Business] = relationship(back_populates="hours")

    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("closes_at > opens_at", name="closes_after_opens"),
    )
