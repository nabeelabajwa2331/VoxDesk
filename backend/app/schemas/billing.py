import re
import uuid
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from app.db.enums import PaymentMethod, PaymentStatus, Plan, SubscriptionStatus
from app.schemas.common import OMIT_IF_NONE, CamelModel, RequiredText, UtcDateTime


class PaymentOut(CamelModel):
    """frontend/src/types/domain.ts Payment. Amounts are in rupees (PKR)."""

    id: uuid.UUID
    method: PaymentMethod
    status: PaymentStatus
    amount: float
    currency: str
    period_start: UtcDateTime | None = Field(**OMIT_IF_NONE)
    period_end: UtcDateTime | None = Field(**OMIT_IF_NONE)
    transaction_reference: str | None = Field(**OMIT_IF_NONE)
    paid_on: date | None = Field(**OMIT_IF_NONE)
    # Why a transfer was rejected or a card payment failed.
    reason: str | None = Field(**OMIT_IF_NONE)
    reviewed_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    created_at: UtcDateTime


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
    plan: Literal["PRO"]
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
    amount: float
    currency: str
    # Quote this in the transfer description so the admin can match it.
    reference: str


REFERENCE = re.compile(r"^[A-Z0-9][A-Z0-9/_.-]{3,63}$")


class BankTransferIn(CamelModel):
    """What the owner reports after transferring. The amount is not taken from the client:
    the admin checks the real amount on the bank statement before approving."""

    transaction_reference: str = Field(max_length=100)
    paid_on: date
    payer_name: RequiredText = Field(max_length=120)
    payer_bank: RequiredText = Field(max_length=120)

    @field_validator("transaction_reference")
    @classmethod
    def _reference(cls, v: str) -> str:
        normalised = re.sub(r"\s+", "", v).upper()
        if not REFERENCE.match(normalised):
            raise ValueError("Enter the transaction ID / reference from your bank (4 to 64 letters or digits).")
        return normalised
