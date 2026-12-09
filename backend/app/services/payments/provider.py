"""The interface a card payment gateway implements (Safepay first; others can follow).

Rules every implementation keeps:
- `verify_webhook` checks the signature over the raw request body, in constant time,
  before anything is parsed; it raises InvalidWebhook otherwise.
- A payment counts only after `fetch_payment` re-reads it from the provider and the amount
  and currency match what the server charged; webhook contents alone are not trusted.
"""

from dataclasses import dataclass
from typing import Protocol

from app.models import Payment


class InvalidWebhook(Exception):
    pass


@dataclass(frozen=True)
class ProviderEvent:
    event_id: str  # for idempotency (payment_events)
    type: str
    payment_ref: str | None  # tracker / transaction the event is about
    data: dict


@dataclass(frozen=True)
class ProviderPayment:
    ref: str
    paid: bool
    amount_paisa: int
    currency: str


class PaymentProvider(Protocol):
    name: str

    def start_checkout(self, payment: Payment, success_url: str, cancel_url: str) -> tuple[str, str]:
        """Create the provider-side payment for `payment`; return (provider_ref, checkout_url)."""

    def verify_webhook(self, raw_body: bytes, headers: dict[str, str]) -> ProviderEvent: ...

    def fetch_payment(self, provider_ref: str) -> ProviderPayment: ...
