"""Calls handled by the AI receptionist (browser test calls now; phone calls later)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import enums
from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.db.enums import CallMode, CallOutcome, MinuteGrantKind


class Call(UUIDPk, Timestamps, Base):
    """One conversation. The API creates it (with the LiveKit room); the voice agent fills in
    the transcript, outcome and usage when the call ends."""

    __tablename__ = "calls"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    mode: Mapped[CallMode] = mapped_column(enums.call_mode)
    room_name: Mapped[str] = mapped_column(String(120), unique=True)
    started_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    caller_name: Mapped[str | None] = mapped_column(String(120))
    caller_phone: Mapped[str | None] = mapped_column(String(32))
    started_at: Mapped[datetime | None]  # when the agent joined
    ended_at: Mapped[datetime | None]
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[CallOutcome] = mapped_column(enums.call_outcome, server_default=CallOutcome.IN_PROGRESS.value)
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("appointments.id", ondelete="SET NULL"))
    summary: Mapped[str | None] = mapped_column(Text)
    # [{"role": "caller"|"agent", "text": "...", "at": iso}]
    transcript: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # Model usage reported by LiveKit (tokens, audio seconds, characters) for cost tracking.
    usage: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # How the call was paid for (app/services/minutes.py), set once when it ends: seconds from
    # the plan's monthly minutes, from extra minutes, and beyond both (not charged).
    plan_seconds: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    extra_seconds: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    unbilled_seconds: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    billed_at: Mapped[datetime | None]

    __table_args__ = (
        Index(None, "business_id", "created_at"),
        CheckConstraint("plan_seconds >= 0 AND extra_seconds >= 0 AND unbilled_seconds >= 0", name="billed_seconds_nonneg"),
    )


class MinuteGrant(UUIDPk, CreatedAt, Base):
    """Extra AI minutes added to a business (insert-only ledger). The balance is the sum of
    grants minus the extra seconds calls used; extra minutes never expire."""

    __tablename__ = "minute_grants"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    kind: Mapped[MinuteGrantKind] = mapped_column(enums.minute_grant_kind)
    seconds: Mapped[int] = mapped_column(Integer)  # negative only for an ADJUSTMENT taking minutes back
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id"), unique=True)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index(None, "business_id"),
        CheckConstraint("seconds <> 0", name="seconds_nonzero"),
        CheckConstraint("kind = 'ADJUSTMENT' OR seconds > 0", name="only_adjustments_negative"),
        CheckConstraint("(kind = 'PURCHASE') = (payment_id IS NOT NULL)", name="purchase_has_payment"),
        # The free trial is given once per business.
        Index("uq_minute_grants_trial_business_id", "business_id", unique=True, postgresql_where=text("kind = 'TRIAL'")),
    )
