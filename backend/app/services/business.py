"""Business (tenant) reads and updates, shaped as the frontend's Business type."""

import uuid

from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.db.enums import Plan
from app.models import Business, BusinessHours, ReceptionistConfig
from app.schemas.session import BusinessOut, BusinessPatch, CancellationPolicy, NotificationPreferences
from app.services.hours import replace_week, week_out
from app.services.payments.entitlement import effective_plan


def business_plan(db: Session, business_id: uuid.UUID) -> Plan:
    """A paid plan only while its paid period (plus grace) lasts; no subscription row = FREE.
    See app/services/payments/entitlement.py."""
    return effective_plan(db, business_id)


def require_paid(db: Session, business_id: uuid.UUID, message: str) -> None:
    """Any paid plan (Starter, Pro, Professional) unlocks the paid features."""
    if business_plan(db, business_id) == Plan.FREE:
        raise ApiError(402, "PLAN_REQUIRED", message)


def default_receptionist_config(business: Business) -> ReceptionistConfig:
    return ReceptionistConfig(
        business_id=business.id,
        agent_name="Receptionist",
        greeting=f"Hello, thank you for calling {business.name}. How can I help you today?",
    )


def business_out(db: Session, business: Business) -> BusinessOut:
    receptionist = db.get(ReceptionistConfig, business.id)
    return BusinessOut(
        id=business.id,
        name=business.name,
        phone=business.phone or "",
        email=business.email or "",
        address=business.address or "",
        time_zone=business.time_zone,
        currency=business.currency,
        locale=business.locale,
        date_format=business.date_format,
        plan=business_plan(db, business.id),
        working_hours=week_out(business.hours),
        cancellation_policy=CancellationPolicy(
            notice_hours=business.cancel_notice_hours,
            allow_retain=business.cancel_allow_retain,
            note=business.cancel_policy_note,
        ),
        notifications=NotificationPreferences(
            new_booking=business.notify_new_booking,
            cancellation=business.notify_cancellation,
            daily_summary=business.notify_daily_summary,
            channel=business.notify_channel,
        ),
        receptionist_active=receptionist.is_active if receptionist else False,
    )


def update_business(db: Session, business: Business, patch: BusinessPatch) -> None:
    """Apply only the fields the client sent. Caller commits."""
    sent = patch.model_fields_set

    for field in ("name", "time_zone", "currency", "locale", "date_format"):
        value = getattr(patch, field)
        if field in sent and value is not None:
            setattr(business, field, value)
    for field in ("phone", "email", "address"):  # optional text: "" clears it
        if field in sent:
            value = (getattr(patch, field) or "").strip()
            setattr(business, field, value or None)

    if "working_hours" in sent and patch.working_hours is not None:
        replace_week(db, business.hours, patch.working_hours, BusinessHours)

    if "cancellation_policy" in sent and patch.cancellation_policy is not None:
        p = patch.cancellation_policy
        business.cancel_notice_hours = p.notice_hours
        business.cancel_allow_retain = p.allow_retain
        business.cancel_policy_note = p.note

    if "notifications" in sent and patch.notifications is not None:
        n = patch.notifications
        business.notify_new_booking = n.new_booking
        business.notify_cancellation = n.cancellation
        business.notify_daily_summary = n.daily_summary
        business.notify_channel = n.channel

    if "receptionist_active" in sent and patch.receptionist_active is not None:
        config = db.get(ReceptionistConfig, business.id)
        if config is None:
            config = default_receptionist_config(business)
            db.add(config)
        config.is_active = patch.receptionist_active
