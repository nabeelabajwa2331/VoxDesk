import re
import uuid
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from app.db.enums import PAID_PLANS, PaymentMethod, PaymentPurpose, PaymentStatus, Plan, SubscriptionStatus
from app.schemas.common import OMIT_IF_NONE, CamelModel, RequiredText, UtcDateTime


class PaymentOut(CamelModel):
    """frontend/src/types/domain.ts Payment. Amounts are in rupees (PKR)."""

    id: uuid.UUID
    method: PaymentMethod
    status: PaymentStatus
    amount: float
    currency: str
    # What it bought: a month of `plan`, or `minutes` extra minutes.
    purpose: PaymentPurpose
    plan: Plan | None = Field(**OMIT_IF_NONE)
    minutes: int | None = Field(**OMIT_IF_NONE)
    period_start: UtcDateTime | None = Field(**OMIT_IF_NONE)
    period_end: UtcDateTime | None = Field(**OMIT_IF_NONE)
    transaction_reference: str | None = Field(**OMIT_IF_NONE)
    paid_on: date | None = Field(**OMIT_IF_NONE)
    # Why a transfer was rejected or a card payment failed.
    reason: str | None = Field(**OMIT_IF_NONE)
    reviewed_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    created_at: UtcDateTime


class MinutesOut(CamelModel):
    """AI receptionist minutes, whole minutes rounded down (frontend MinutesBalance)."""

    plan: Plan  # whose monthly minutes apply now
    included: int  # the plan's minutes this period
    used: int  # of those
    plan_left: int
    extra_left: int  # bought / trial minutes, kept until used
    remaining: int
    period_start: UtcDateTime | None = Field(**OMIT_IF_NONE)
    period_end: UtcDateTime | None = Field(**OMIT_IF_NONE)
    # Out of minutes: the AI only takes messages.
    message_only: bool


class SubscriptionOut(CamelModel):
    """frontend/src/types/domain.ts Subscription."""

    plan: Plan
    status: SubscriptionStatus
    price_label: str | None = Field(**OMIT_IF_NONE)
    current_period_end: UtcDateTime | None = Field(**OMIT_IF_NONE)
    cancel_at_period_end: bool
    has_billing_account: bool
    # How the current period was paid for.
    method: PaymentMethod | None = Field(**OMIT_IF_NONE)
    auto_renew: bool = False
    # A bank transfer waiting for the admin's check.
    pending_payment: PaymentOut | None = Field(**OMIT_IF_NONE)
    # A different plan already paid for, starting when the current period ends.
    next_plan: Plan | None = Field(**OMIT_IF_NONE)
    minutes: MinutesOut


class PlanOptionOut(CamelModel):
    plan: Plan
    name: str
    minutes: int
    price: float  # rupees a month


class PlansOut(CamelModel):
    """Prices are set on the server (backend/.env)."""

    plans: list[PlanOptionOut]
    extra_minute_price: float  # rupees
    min_extra_minutes: int
    max_extra_minutes: int
    trial_minutes: int
    currency: str = "PKR"


class _ReturnPath(CamelModel):
    # A path inside the frontend, e.g. /owner/settings. Never a full URL: the payment page
    # redirects the browser here, so accepting any URL would be an open redirect.
    return_path: str = Field(default="/owner/settings", max_length=500)

    @field_validator("return_path")
    @classmethod
    def _relative(cls, v: str) -> str:
        parts = urlsplit(v)
        if not v.startswith("/") or v.startswith("//") or "\\" in v or parts.scheme or parts.netloc:
            raise ValueError("Use a path inside the app, such as /owner/settings.")
        return v


class CheckoutIn(_ReturnPath):
    plan: Literal["STARTER", "PRO", "PROFESSIONAL"]
    method: Literal[PaymentMethod.SAFEPAY_CARD, PaymentMethod.SAFEPAY_RECURRING] = PaymentMethod.SAFEPAY_CARD


class PortalIn(_ReturnPath):
    pass


class RedirectOut(CamelModel):
    url: str


class BankDetailsOut(CamelModel):
    account_title: str
    bank_name: str
    iban: str | None = Field(**OMIT_IF_NONE)
    account_number: str | None = Field(**OMIT_IF_NONE)
    currency: str
    # Quote this in the transfer description so the admin can match it.
    reference: str


REFERENCE = re.compile(r"^[A-Z0-9][A-Z0-9/_.-]{3,63}$")


class BankTransferIn(CamelModel):
    """What the owner reports after transferring. The amount is not taken from the client:
    the admin checks the real amount on the bank statement before approving."""

    # What the transfer pays for: a month of `plan`, or `minutes` extra minutes. The amount
    # due is worked out on the server from these.
    purpose: PaymentPurpose = PaymentPurpose.PLAN
    plan: Plan | None = Plan.PRO
    minutes: int | None = None
    transaction_reference: str = Field(max_length=100)
    paid_on: date
    payer_name: RequiredText = Field(max_length=120)
    payer_bank: RequiredText = Field(max_length=120)

    @model_validator(mode="after")
    def _item(self) -> "BankTransferIn":
        from app.services.payments.plans import MAX_EXTRA_MINUTES, MIN_EXTRA_MINUTES

        if self.purpose == PaymentPurpose.PLAN:
            if self.plan not in PAID_PLANS:
                raise ValueError("Choose Starter, Pro or Professional.")
            self.minutes = None
        else:
            if self.minutes is None or not MIN_EXTRA_MINUTES <= self.minutes <= MAX_EXTRA_MINUTES:
                raise ValueError(f"Buy between {MIN_EXTRA_MINUTES} and {MAX_EXTRA_MINUTES:,} extra minutes.")
            self.plan = None
        return self

    @field_validator("transaction_reference")
    @classmethod
    def _reference(cls, v: str) -> str:
        normalised = re.sub(r"\s+", "", v).upper()
        if not REFERENCE.match(normalised):
            raise ValueError("Enter the transaction ID / reference from your bank (4 to 64 letters or digits).")
        return normalised
