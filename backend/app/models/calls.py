"""Calls handled by the AI receptionist (browser test calls now; phone calls later)."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import enums
from app.db.base import Base, Timestamps, UUIDPk
from app.db.enums import CallMode, CallOutcome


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

    __table_args__ = (Index(None, "business_id", "created_at"),)
