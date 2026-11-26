"""Integrations (Google Calendar), Stripe subscription state and processed webhook events."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, FetchedValue, ForeignKey, LargeBinary, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import enums
from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.db.enums import IntegrationStatus, Plan, SubscriptionStatus


class BusinessIntegration(UUIDPk, Timestamps, Base):
    """provider is the frontend Integration.id (e.g. 'google-calendar'); name/description live in code."""

    __tablename__ = "business_integrations"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(40))
    status: Mapped[IntegrationStatus] = mapped_column(
        enums.integration_status, server_default=IntegrationStatus.DISCONNECTED.value
    )
    account_label: Mapped[str | None] = mapped_column(String(255))
    # OAuth tokens, encrypted by the application before storage.
    access_token_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    refresh_token_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    token_expires_at: Mapped[datetime | None]
    last_sync_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("business_id", "provider"),
        CheckConstraint("provider ~ '^[a-z0-9-]+$'", name="provider_slug"),
    )


class Subscription(CreatedAt, Base):
    """Source of truth for the plan. Written only by Stripe webhooks. No row = FREE."""

    __tablename__ = "subscriptions"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    plan: Mapped[Plan] = mapped_column(enums.plan, server_default=Plan.FREE.value)
    status: Mapped[SubscriptionStatus] = mapped_column(
        enums.subscription_status, server_default=SubscriptionStatus.NONE.value
    )
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), unique=True)  # hasBillingAccount
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    stripe_price_id: Mapped[str | None] = mapped_column(String(255))
    price_label: Mapped[str | None] = mapped_column(String(60))
    current_period_end: Mapped[datetime | None]
    cancel_at_period_end: Mapped[bool] = mapped_column(server_default=text("false"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), server_onupdate=FetchedValue())


class StripeEvent(Base):
    """Each Stripe webhook event id is processed once."""

    __tablename__ = "stripe_events"

    event_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    processed_at: Mapped[datetime | None]
