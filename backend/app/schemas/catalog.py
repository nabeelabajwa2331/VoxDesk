"""Staff, services, customers and appointments (frontend types of the same names)."""

import uuid
from typing import Literal

from pydantic import Field

from app.db.enums import AppointmentStatus, BookingSource
from app.schemas.common import (
    OMIT_IF_NONE,
    CamelModel,
    DayHours,
    Money,
    OptionalEmail,
    OptionalText,
    RequiredText,
    UtcDateTime,
    WeeklyHours,
)

# ---- staff -------------------------------------------------------------------------------


class StaffOut(CamelModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    title: str
    phone: str
    email: str
    active: bool
    service_ids: list[uuid.UUID]
    working_hours: list[DayHours | None]
    upcoming_count: int
    month_count: int
    # Sign-in state: NONE (no login), INVITED (open email invitation), ACTIVE (has a login).
    login: Literal["NONE", "INVITED", "ACTIVE"] = "NONE"


class StaffCreate(CamelModel):
    name: RequiredText = Field(max_length=120)
    title: RequiredText = Field(max_length=80)
    phone: RequiredText = Field(max_length=32)
    email: OptionalEmail = None
    service_ids: list[uuid.UUID] = []
    working_hours: WeeklyHours


class StaffPatch(CamelModel):
    name: RequiredText | None = Field(default=None, max_length=120)
    title: RequiredText | None = Field(default=None, max_length=80)
    phone: RequiredText | None = Field(default=None, max_length=32)
    email: OptionalEmail = None
    service_ids: list[uuid.UUID] | None = None
    working_hours: WeeklyHours | None = None


# ---- services ----------------------------------------------------------------------------


class ServiceOut(CamelModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    description: str
    duration_min: int
    price: float
    staff_ids: list[uuid.UUID]
    active: bool


class ServiceCreate(CamelModel):
    name: RequiredText = Field(max_length=120)
    description: str = Field(default="", max_length=2000)
    duration_min: int = Field(gt=0, le=1440)
    price: Money
    staff_ids: list[uuid.UUID] = []
    active: bool = True


class ServicePatch(CamelModel):
    name: RequiredText | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    duration_min: int | None = Field(default=None, gt=0, le=1440)
    price: Money | None = None
    staff_ids: list[uuid.UUID] | None = None
    active: bool | None = None


# ---- customers ---------------------------------------------------------------------------


class CustomerOut(CamelModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    # Contact details are left out for STAFF viewers.
    phone: str | None = Field(**OMIT_IF_NONE)
    email: str | None = Field(**OMIT_IF_NONE)
    notes: str | None = Field(**OMIT_IF_NONE)
    created_at: UtcDateTime
    appointment_count: int
    last_appointment_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    next_appointment_at: UtcDateTime | None = Field(**OMIT_IF_NONE)


class CustomerCreate(CamelModel):
    name: RequiredText = Field(max_length=120)
    phone: RequiredText = Field(max_length=32)
    email: OptionalEmail = None
    notes: OptionalText = Field(default=None, max_length=4000)


class CustomerPatch(CamelModel):
    name: RequiredText | None = Field(default=None, max_length=120)
    phone: RequiredText | None = Field(default=None, max_length=32)
    email: OptionalEmail = None
    notes: OptionalText = Field(default=None, max_length=4000)


# ---- appointments ------------------------------------------------------------------------


class AppointmentOut(CamelModel):
    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str | None = Field(**OMIT_IF_NONE)  # hidden from STAFF
    staff_id: uuid.UUID
    staff_name: str
    service_id: uuid.UUID
    service_name: str
    start: UtcDateTime
    end: UtcDateTime
    status: AppointmentStatus
    source: BookingSource
    price: float | None = Field(**OMIT_IF_NONE)  # hidden from STAFF
    notes: str | None = Field(**OMIT_IF_NONE)
    customer_notes: str | None = Field(**OMIT_IF_NONE)
    cancel_requested: bool
    created_at: UtcDateTime
    updated_at: UtcDateTime
