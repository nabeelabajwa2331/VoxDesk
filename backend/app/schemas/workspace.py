"""Activity feed, notifications, analytics, receptionist settings and integrations (frontend types)."""

import uuid
from datetime import date
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator

from app.db.enums import ActivityActor, ActivityKind, AfterHoursMode, IntegrationStatus
from app.schemas.common import OMIT_IF_NONE, CamelModel, RequiredText, UtcDateTime

# ---- feed --------------------------------------------------------------------------------


class ActivityOut(CamelModel):
    id: uuid.UUID
    kind: ActivityKind
    actor: ActivityActor
    actor_name: str | None = Field(**OMIT_IF_NONE)
    text: str
    created_at: UtcDateTime


class NotificationOut(CamelModel):
    id: uuid.UUID
    title: str
    body: str
    created_at: UtcDateTime
    read: bool
    href: str | None = Field(**OMIT_IF_NONE)


# ---- analytics ---------------------------------------------------------------------------


class DailyPoint(CamelModel):
    date: date
    booked: int
    cancelled: int
    revenue: float


class PeriodSummary(CamelModel):
    appointments: int
    revenue: float
    cancellation_rate: float


class ServiceStat(CamelModel):
    service_id: uuid.UUID
    name: str
    count: int
    revenue: float


class StaffStat(CamelModel):
    staff_id: uuid.UUID
    name: str
    title: str
    count: int
    revenue: float
    cancellation_rate: float
    utilisation: float


class AnalyticsOut(CamelModel):
    from_: date = Field(alias="from")
    to: date
    appointments: int
    confirmed: int
    cancellations: int
    cancellation_rate: float
    revenue: float
    previous: PeriodSummary
    daily: list[DailyPoint]
    services: list[ServiceStat]
    staff: list[StaffStat]


# ---- receptionist ------------------------------------------------------------------------

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class FaqIn(CamelModel):
    id: str | None = None  # new FAQs carry a temporary id from the browser
    question: RequiredText = Field(max_length=500)
    answer: RequiredText = Field(max_length=2000)


class FaqOut(CamelModel):
    id: uuid.UUID
    question: str
    answer: str


class BookingRules(CamelModel):
    allow_booking: bool
    require_confirmation: bool
    min_notice_hours: int = Field(ge=0, le=720)
    max_days_ahead: int = Field(gt=0, le=365)


class CancellationRules(CamelModel):
    allow_cancellation: bool
    send_to_reception: bool


class EscalationRules(CamelModel):
    transfer_number: str = Field(default="", max_length=32)
    transfer_on_request: bool
    transfer_keywords: list[ShortText] = Field(default=[], max_length=50)
    after_hours: AfterHoursMode


class ReceptionistConfigOut(CamelModel):
    active: bool
    name: str
    greeting: str
    languages: list[str]
    faqs: list[FaqOut]
    booking: BookingRules
    cancellation: CancellationRules
    escalation: EscalationRules


class ReceptionistConfigIn(CamelModel):
    active: bool
    name: RequiredText = Field(max_length=60)
    greeting: RequiredText = Field(max_length=1000)
    languages: list[ShortText] = Field(max_length=10)
    faqs: list[FaqIn] = Field(default=[], max_length=100)
    booking: BookingRules
    cancellation: CancellationRules
    escalation: EscalationRules

    @field_validator("languages")
    @classmethod
    def _languages(cls, v: list[str]) -> list[str]:
        v = list(dict.fromkeys(x for x in v if x))
        if not v:
            raise ValueError("Choose at least one language.")
        return v


class TestMessageIn(CamelModel):
    message: RequiredText = Field(max_length=1000)


class TestReplyOut(CamelModel):
    reply: str
    intent: str
    note: str


# ---- integrations ------------------------------------------------------------------------


class IntegrationOut(CamelModel):
    id: str
    name: str
    description: str
    status: IntegrationStatus
    account: str | None = Field(**OMIT_IF_NONE)
    last_sync_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    error: str | None = Field(**OMIT_IF_NONE)
