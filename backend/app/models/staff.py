"""Bookable staff, their availability, services, and which staff offer which service."""

import uuid
from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Timestamps, UUIDPk


class Staff(UUIDPk, Timestamps, Base):
    """A person who can be booked. May exist before (or without) a login."""

    __tablename__ = "staff"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(CITEXT)
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))

    working_hours: Mapped[list["StaffWorkingHours"]] = relationship(
        cascade="all, delete-orphan", order_by="StaffWorkingHours.weekday"
    )
    breaks: Mapped[list["StaffBreak"]] = relationship(cascade="all, delete-orphan")
    # Read-only view; write StaffService rows directly so business_id is set.
    services: Mapped[list["Service"]] = relationship(
        secondary="staff_services",
        primaryjoin="Staff.id == StaffService.staff_id",
        secondaryjoin="Service.id == StaffService.service_id",
        viewonly=True,
    )

    # Target for composite FKs (child.business_id, child.staff_id) -> staff.
    __table_args__ = (
        UniqueConstraint("id", "business_id"),
        CheckConstraint(r"name ~ '\S'", name="name_not_blank"),
    )


class StaffWorkingHours(Base):
    """Weekly hours per staff member. A missing weekday means day off. 0 = Sunday."""

    __tablename__ = "staff_working_hours"

    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id", ondelete="CASCADE"), primary_key=True)
    weekday: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    opens_at: Mapped[time]
    closes_at: Mapped[time]

    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("closes_at > opens_at", name="closes_after_opens"),
    )


class StaffBreak(UUIDPk, Base):
    """Recurring break. weekday NULL = applies on every working day."""

    __tablename__ = "staff_breaks"

    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id", ondelete="CASCADE"), index=True)
    weekday: Mapped[int | None] = mapped_column(SmallInteger)
    starts_at: Mapped[time]
    ends_at: Mapped[time]
    label: Mapped[str] = mapped_column(String(60), server_default="Break")

    __table_args__ = (
        CheckConstraint("weekday IS NULL OR weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("ends_at > starts_at", name="ends_after_starts"),
    )


class StaffTimeOff(UUIDPk, CreatedAt, Base):
    """Dated unavailable block (leave, training…). Blocks availability."""

    __tablename__ = "staff_time_off"

    business_id: Mapped[uuid.UUID]
    staff_id: Mapped[uuid.UUID]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    label: Mapped[str] = mapped_column(String(80))

    __table_args__ = (
        ForeignKeyConstraint(["staff_id", "business_id"], ["staff.id", "staff.business_id"], ondelete="CASCADE"),
        CheckConstraint("ends_at > starts_at", name="ends_after_starts"),
        Index(None, "staff_id", "starts_at"),
    )


class Service(UUIDPk, Timestamps, Base):
    __tablename__ = "services"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, server_default="")
    duration_min: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))

    staff: Mapped[list[Staff]] = relationship(
        secondary="staff_services",
        primaryjoin="Service.id == StaffService.service_id",
        secondaryjoin="Staff.id == StaffService.staff_id",
        viewonly=True,
    )

    __table_args__ = (
        UniqueConstraint("id", "business_id"),
        CheckConstraint("duration_min > 0 AND duration_min <= 1440", name="duration_range"),
        CheckConstraint("price >= 0 AND price <> 'NaN'", name="price_nonneg"),
        CheckConstraint(r"name ~ '\S'", name="name_not_blank"),
    )


# Service names are unique per business, ignoring case and surrounding spaces.
Index("uq_services_business_id_lower_name", Service.business_id, func.lower(func.btrim(Service.name)), unique=True)


class StaffService(Base):
    """Which staff member offers which service (replaces serviceIds/staffIds arrays)."""

    __tablename__ = "staff_services"

    business_id: Mapped[uuid.UUID]
    staff_id: Mapped[uuid.UUID]
    service_id: Mapped[uuid.UUID] = mapped_column(index=True)

    __table_args__ = (
        PrimaryKeyConstraint("staff_id", "service_id"),
        # Both sides must belong to the same business.
        ForeignKeyConstraint(["staff_id", "business_id"], ["staff.id", "staff.business_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["service_id", "business_id"], ["services.id", "services.business_id"], ondelete="CASCADE"),
    )
