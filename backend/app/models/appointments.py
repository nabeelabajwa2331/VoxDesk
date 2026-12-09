"""Appointments, cancellation requests and idempotency keys for booking writes."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import enums
from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.db.enums import AppointmentStatus, BookingSource, CancellationStatus
from app.models.customers import Customer
from app.models.staff import Service, Staff


class Appointment(UUIDPk, Timestamps, Base):
    """customer/staff/service names are joined in; `cancelRequested` = an OPEN request exists.

    Triggers (migration 0006) also require the staff member to offer the service when an
    appointment is created or moved to another staff member or service.
    """

    __tablename__ = "appointments"

    business_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID]
    staff_id: Mapped[uuid.UUID]
    service_id: Mapped[uuid.UUID]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    status: Mapped[AppointmentStatus] = mapped_column(enums.appointment_status)
    source: Mapped[BookingSource] = mapped_column(enums.booking_source)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # snapshot of the service price at booking
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None] = mapped_column(Text)

    customer: Mapped[Customer] = relationship(primaryjoin="Appointment.customer_id == Customer.id", foreign_keys="Appointment.customer_id")
    staff: Mapped[Staff] = relationship(primaryjoin="Appointment.staff_id == Staff.id", foreign_keys="Appointment.staff_id")
    service: Mapped[Service] = relationship(primaryjoin="Appointment.service_id == Service.id", foreign_keys="Appointment.service_id")

    __table_args__ = (
        UniqueConstraint("id", "business_id"),
        # Every reference must belong to the same business as the appointment.
        ForeignKeyConstraint(["customer_id", "business_id"], ["customers.id", "customers.business_id"]),
        ForeignKeyConstraint(["staff_id", "business_id"], ["staff.id", "staff.business_id"]),
        ForeignKeyConstraint(["service_id", "business_id"], ["services.id", "services.business_id"]),
        CheckConstraint("ends_at > starts_at", name="ends_after_starts"),
        CheckConstraint("price >= 0 AND price <> 'NaN'", name="price_nonneg"),
        CheckConstraint("(status = 'CANCELLED') = (cancelled_at IS NOT NULL)", name="cancelled_at_matches_status"),
        # A staff member can never have two overlapping non-cancelled appointments,
        # whichever channel (AI call, reception, online) books them.
        ExcludeConstraint(
            ("staff_id", "="),
            (text("tstzrange(starts_at, ends_at, '[)')"), "&&"),
            name="ex_appointments_staff_no_overlap",
            using="gist",
            where=text("status <> 'CANCELLED'"),
        ),
        Index(None, "business_id", "starts_at"),
        Index(None, "staff_id", "starts_at"),
        Index(None, "customer_id", "starts_at"),
    )


class CancellationRequest(UUIDPk, Base):
    __tablename__ = "cancellation_requests"

    business_id: Mapped[uuid.UUID]
    appointment_id: Mapped[uuid.UUID]
    channel: Mapped[BookingSource] = mapped_column(enums.booking_source)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[CancellationStatus] = mapped_column(
        enums.cancellation_status, server_default=CancellationStatus.OPEN.value
    )
    requested_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    resolved_at: Mapped[datetime | None]
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolution_note: Mapped[str | None] = mapped_column(Text)  # the "keep booking" note

    appointment: Mapped[Appointment] = relationship(
        primaryjoin="CancellationRequest.appointment_id == Appointment.id", foreign_keys="CancellationRequest.appointment_id"
    )

    __table_args__ = (
        ForeignKeyConstraint(["appointment_id", "business_id"], ["appointments.id", "appointments.business_id"]),
        CheckConstraint("(status = 'OPEN') = (resolved_at IS NULL)", name="resolved_at_matches_status"),
        # At most one open request per appointment.
        Index(
            "uq_cancellation_requests_open_appointment_id",
            "appointment_id",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
        Index(None, "business_id", "status", "requested_at"),
    )


class IdempotencyKey(CreatedAt, Base):
    """Replays of create/reschedule with the same key return the original result."""

    __tablename__ = "idempotency_keys"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    operation: Mapped[str] = mapped_column(String(40))  # 'appointment.create' | 'appointment.reschedule'
    key: Mapped[str] = mapped_column(String(100))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resource_id: Mapped[uuid.UUID]
    # SHA-256 of the canonical request body (app.db.idempotency.request_fingerprint).
    # Same key + same hash = replay; same key + different hash = client bug, rejected.
    request_hash: Mapped[str] = mapped_column(CHAR(64))

    __table_args__ = (
        PrimaryKeyConstraint("business_id", "operation", "key"),
        Index(None, "created_at"),  # periodic purge of old keys
    )
