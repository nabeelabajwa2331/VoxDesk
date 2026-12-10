"""Payment history, provider webhook idempotency and the billing audit trail.

Every way of paying (Safepay card, Safepay recurring, bank transfer) leaves a `payments`
row. Only app/services/payments/entitlement.py turns a payment into paid Pro time.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, CHAR, CheckConstraint, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import enums
from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.db.enums import PaymentMethod, PaymentPurpose, PaymentStatus, Plan

AUDIT_ACTORS = ("OWNER", "ADMIN", "SYSTEM", "SAFEPAY")


class Payment(UUIDPk, Timestamps, Base):
    """One payment attempt. The amount is always set by the server, in paisa."""

    __tablename__ = "payments"

    # No cascade: payment records outlive accidental deletes and must be removed on purpose.
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id"))
    method: Mapped[PaymentMethod] = mapped_column(enums.payment_method)
    status: Mapped[PaymentStatus] = mapped_column(enums.payment_status)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    # What it buys: a month of `plan`, or `minutes` extra AI minutes.
    purpose: Mapped[PaymentPurpose] = mapped_column(enums.payment_purpose, server_default=PaymentPurpose.PLAN.value)
    plan: Mapped[Plan | None] = mapped_column(enums.plan)
    minutes: Mapped[int | None]
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="PKR")
    # The Pro time this payment bought; set when it succeeds.
    period_start: Mapped[datetime | None]
    period_end: Mapped[datetime | None]
    # Safepay tracker / transaction token.
    provider_ref: Mapped[str | None] = mapped_column(String(255))
    # Bank transfer details as submitted by the owner (stored normalised: upper case, no spaces).
    transaction_reference: Mapped[str | None] = mapped_column(String(64))
    payer_name: Mapped[str | None] = mapped_column(String(120))
    payer_bank: Mapped[str | None] = mapped_column(String(120))
    paid_on: Mapped[date | None]
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Admin review (bank transfers).
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[datetime | None]
    review_note: Mapped[str | None] = mapped_column(Text)
    # Shown to the owner: why a transfer was rejected or a card payment failed.
    failure_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("amount_paisa > 0", name="amount_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint("method <> 'BANK_TRANSFER' OR transaction_reference IS NOT NULL", name="bank_transfer_has_reference"),
        CheckConstraint(
            "(purpose = 'PLAN' AND plan IS NOT NULL AND plan <> 'FREE' AND minutes IS NULL)"
            " OR (purpose = 'MINUTES' AND plan IS NULL AND minutes > 0)",
            name="purpose_matches_item",
        ),
        Index(None, "business_id", "created_at"),
        Index("uq_payments_method_provider_ref", "method", "provider_ref", unique=True),
        # One bank transfer waiting for review per business.
        Index(
            "uq_payments_open_bank_transfer_business_id",
            "business_id",
            unique=True,
            postgresql_where=text("method = 'BANK_TRANSFER' AND status = 'PENDING_REVIEW'"),
        ),
        # A bank transaction reference can be used once (again only after a rejection).
        Index(
            "uq_payments_bank_transaction_reference",
            "transaction_reference",
            unique=True,
            postgresql_where=text("method = 'BANK_TRANSFER' AND status <> 'REJECTED'"),
        ),
    )


class PaymentEvent(Base):
    """A provider webhook event, processed once per (provider, event_id)."""

    __tablename__ = "payment_events"

    provider: Mapped[str] = mapped_column(String(20), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    processed_at: Mapped[datetime | None]


class BillingAuditLog(UUIDPk, CreatedAt, Base):
    """Append-only record of every billing action. `details` never holds secrets or card data."""

    __tablename__ = "billing_audit_log"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id"))
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    actor: Mapped[str] = mapped_column(String(20))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_label: Mapped[str | None] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    __table_args__ = (
        CheckConstraint(f"actor IN ({', '.join(repr(a) for a in AUDIT_ACTORS)})", name="actor_known"),
        Index(None, "business_id", "created_at"),
    )
