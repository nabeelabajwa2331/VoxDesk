"""AI receptionist settings (ReceptionistConfig) and its FAQs."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, FetchedValue, ForeignKey, Index, SmallInteger, String, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import enums
from app.db.base import Base, Timestamps, UUIDPk
from app.db.enums import AfterHoursMode


class ReceptionistConfig(Base):
    """One per business. is_active is the single source of Business.receptionistActive."""

    __tablename__ = "receptionist_configs"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    is_active: Mapped[bool] = mapped_column(server_default=text("false"))
    agent_name: Mapped[str] = mapped_column(String(60))
    greeting: Mapped[str] = mapped_column(Text)
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("ARRAY['English']::text[]"))

    # booking
    allow_booking: Mapped[bool] = mapped_column(server_default=text("true"))
    require_confirmation: Mapped[bool] = mapped_column(server_default=text("false"))
    min_notice_hours: Mapped[int] = mapped_column(server_default=text("2"))
    max_days_ahead: Mapped[int] = mapped_column(server_default=text("30"))

    # cancellation
    allow_cancellation: Mapped[bool] = mapped_column(server_default=text("true"))
    send_cancellation_to_reception: Mapped[bool] = mapped_column(server_default=text("true"))

    # escalation
    transfer_number: Mapped[str | None] = mapped_column(String(32))
    transfer_on_request: Mapped[bool] = mapped_column(server_default=text("true"))
    transfer_keywords: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    after_hours: Mapped[AfterHoursMode] = mapped_column(
        enums.after_hours_mode, server_default=AfterHoursMode.TAKE_MESSAGE.value
    )

    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), server_onupdate=FetchedValue())

    faqs: Mapped[list["ReceptionistFaq"]] = relationship(
        cascade="all, delete-orphan", order_by="ReceptionistFaq.position"
    )

    __table_args__ = (
        CheckConstraint("cardinality(languages) >= 1", name="languages_not_empty"),
        CheckConstraint("min_notice_hours >= 0", name="min_notice_hours_nonneg"),
        CheckConstraint("max_days_ahead > 0", name="max_days_ahead_positive"),
    )


class ReceptionistFaq(UUIDPk, Timestamps, Base):
    __tablename__ = "receptionist_faqs"

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("receptionist_configs.business_id", ondelete="CASCADE")
    )
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))

    __table_args__ = (Index(None, "business_id", "position"),)
