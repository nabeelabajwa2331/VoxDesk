import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk


class Customer(UUIDPk, Timestamps, Base):
    __tablename__ = "customers"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id"))
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(32))  # as typed, for display
    # E.164 form (e.g. +923001112233), normalised by the app using businesses.default_country.
    # Caller ID arrives in this form, so AI calls match customers exactly.
    phone_e164: Mapped[str] = mapped_column(String(16))
    email: Mapped[str | None] = mapped_column(CITEXT)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("business_id", "phone_e164"),
        UniqueConstraint("id", "business_id"),
        CheckConstraint("phone_e164 ~ '^\\+[1-9][0-9]{7,14}$'", name="phone_e164_format"),
        CheckConstraint(r"name ~ '\S'", name="name_not_blank"),
    )
