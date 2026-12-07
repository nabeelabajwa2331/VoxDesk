"""Small helpers shared by the tenant services."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import TypeVar
from zoneinfo import ZoneInfo

import phonenumbers
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import not_found, validation

T = TypeVar("T")


def now_utc() -> datetime:
    return datetime.now(UTC)


def get_owned(db: Session, model: type[T], id_: uuid.UUID, business_id: uuid.UUID, what: str) -> T:
    """Fetch a row by id only if it belongs to this business; otherwise 404 (never 403, so
    ids from other tenants are indistinguishable from ids that don't exist)."""
    row = db.scalars(select(model).where(model.id == id_, model.business_id == business_id)).first()  # type: ignore[attr-defined]
    if row is None:
        raise not_found(what)
    return row


def check_ids_owned(db: Session, model: type, ids: list[uuid.UUID], business_id: uuid.UUID, field: str, what: str) -> list[uuid.UUID]:
    """Every id must exist in this business. Returns them de-duplicated, order kept."""
    unique = list(dict.fromkeys(ids))
    if not unique:
        return unique
    found = set(db.scalars(select(model.id).where(model.id.in_(unique), model.business_id == business_id)))
    if len(found) != len(unique):
        message = f"Unknown {what}."
        raise validation(message, {field: message})
    return unique


def to_e164(raw: str, default_country: str) -> str:
    """Normalise a typed phone number (0300 111 2233, +92 300 …) to E.164 (+923001112233)."""
    message = "Enter a full phone number."
    try:
        number = phonenumbers.parse(raw, default_country)
    except phonenumbers.NumberParseException:
        raise validation("Please fix the highlighted fields.", {"phone": message}) from None
    if not phonenumbers.is_possible_number(number):
        raise validation("Please fix the highlighted fields.", {"phone": message})
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def local_day_bounds(day: date, tz: str) -> tuple[datetime, datetime]:
    """[start, end) of a calendar day in the business time zone, as aware datetimes."""
    zone = ZoneInfo(tz)
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
    return start, end


def local_today(tz: str) -> date:
    return datetime.now(ZoneInfo(tz)).date()
