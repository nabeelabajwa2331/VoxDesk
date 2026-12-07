"""Session, user and business shapes (frontend types: Session, User, Business)."""

import re
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.db.enums import DateFormat, NotifyChannel, Plan, UserRole
from app.schemas.common import OMIT_IF_NONE, CamelModel, DayHours, WeeklyHours


class CancellationPolicy(CamelModel):
    notice_hours: int | None = Field(default=None, ge=0)
    allow_retain: bool
    note: str = ""


class NotificationPreferences(CamelModel):
    new_booking: bool
    cancellation: bool
    daily_summary: bool
    channel: NotifyChannel


class BusinessOut(CamelModel):
    id: uuid.UUID
    name: str
    phone: str
    email: str
    address: str
    time_zone: str
    currency: str
    locale: str
    date_format: DateFormat
    plan: Plan
    working_hours: list[DayHours | None]
    cancellation_policy: CancellationPolicy
    notifications: NotificationPreferences
    receptionist_active: bool


class BusinessPatch(CamelModel):
    """Partial update; only the fields sent are changed. `id` and `plan` are ignored."""

    name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    time_zone: str | None = None
    currency: str | None = None
    locale: str | None = Field(default=None, max_length=16)
    date_format: DateFormat | None = None
    working_hours: WeeklyHours | None = None
    cancellation_policy: CancellationPolicy | None = None
    notifications: NotificationPreferences | None = None
    receptionist_active: bool | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("Enter your business name.")
        return v.strip() if v else v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v and not re.match(r"^\S+@\S+\.\S+$", v.strip()):
            raise ValueError("Enter a valid email.")
        return v

    @field_validator("time_zone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Unknown time zone.") from None
        return v

    @field_validator("currency")
    @classmethod
    def _currency(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip().upper()
        if not re.match(r"^[A-Z]{3}$", v):
            raise ValueError("Use a three-letter code such as PKR.")
        return v


class UserOut(CamelModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    email: str
    phone: str
    role: UserRole
    staff_id: uuid.UUID | None = Field(**OMIT_IF_NONE)


class SessionOut(CamelModel):
    user: UserOut
    business: BusinessOut


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)
