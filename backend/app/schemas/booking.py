"""Availability, booking writes, cancellation requests and the staff portal (frontend types)."""

import uuid
from datetime import date
from typing import Literal

from pydantic import AwareDatetime, Field

from app.db.enums import AppointmentStatus, BookingSource, CancellationStatus
from app.schemas.catalog import AppointmentOut, ServiceOut, StaffOut
from app.schemas.common import OMIT_IF_NONE, CamelModel, OptionalText, RequiredText, UtcDateTime
from app.schemas.session import NotificationPreferences, UserOut


class SlotOut(CamelModel):
    start: UtcDateTime
    end: UtcDateTime
    staff_id: uuid.UUID
    staff_name: str


class AppointmentCreate(CamelModel):
    customer_id: uuid.UUID
    service_id: uuid.UUID
    staff_id: uuid.UUID
    start: AwareDatetime
    notes: OptionalText = Field(default=None, max_length=4000)


class RescheduleIn(CamelModel):
    start: AwareDatetime
    staff_id: uuid.UUID


class CancelIn(CamelModel):
    reason: str = Field(default="", max_length=1000)


class StatusIn(CamelModel):
    status: Literal[AppointmentStatus.CONFIRMED, AppointmentStatus.COMPLETED, AppointmentStatus.NO_SHOW]


class CancellationRequestOut(CamelModel):
    id: uuid.UUID
    appointment: AppointmentOut
    requested_at: UtcDateTime
    reason: str | None = Field(**OMIT_IF_NONE)
    channel: BookingSource
    status: CancellationStatus
    resolved_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    resolved_by: str | None = Field(**OMIT_IF_NONE)  # the resolving user's name


class RetainIn(CamelModel):
    note: str = Field(default="", max_length=1000)


# ---- staff portal (/me) ------------------------------------------------------------------


class TimeRange(CamelModel):
    start: UtcDateTime
    end: UtcDateTime


class LabelledRange(TimeRange):
    label: str


class ScheduleDay(CamelModel):
    date: date
    hours: TimeRange | None
    breaks: list[LabelledRange]
    unavailable: list[LabelledRange]


class StaffScheduleOut(CamelModel):
    staff_id: uuid.UUID
    days: list[ScheduleDay]
    appointments: list[AppointmentOut]


class StaffProfileOut(CamelModel):
    user: UserOut
    staff: StaffOut
    services: list[ServiceOut]
    notifications: NotificationPreferences


class ProfilePatch(CamelModel):
    phone: RequiredText | None = Field(default=None, max_length=32)
    email: RequiredText | None = Field(default=None, max_length=320)
    notifications: NotificationPreferences | None = None
