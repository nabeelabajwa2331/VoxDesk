"""Stripe billing: Checkout and Customer Portal sessions, and the webhook that keeps
`subscriptions` current.

The `subscriptions` row is written only from Stripe webhooks, never from a browser
request, so a client can't grant itself the Pro plan. Checkout tags the Stripe
subscription with `metadata.business_id`, so subscription events can be matched to the
business whatever order they arrive in. Each event re-reads the subscription from
Stripe, so an older event delivered late can't overwrite newer state.

The Stripe SDK is imported only when a Stripe call is made and the keys are set, so the
API starts, and the plan can be read, without Stripe configured or installed. Until then
checkout, portal and webhook answer 503.
"""

import json
import logging
import uuid
from datetime import UTC, datetime
from types import ModuleType
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.core.config import get_settings
from app.db.enums import Plan, SubscriptionStatus
from app.models import Business, StripeEvent, Subscription
from app.schemas.billing import SubscriptionOut
from app.services.common import now_utc

# Stripe subscription.status -> ours. "unpaid" and "paused" stop service like a cancellation
# would, while "past_due" keeps Pro during Stripe's retry period.
STATUS_MAP = {
    "active": SubscriptionStatus.ACTIVE,
    "trialing": SubscriptionStatus.TRIALING,
    "past_due": SubscriptionStatus.PAST_DUE,
    "unpaid": SubscriptionStatus.PAST_DUE,
    "incomplete": SubscriptionStatus.INCOMPLETE,
    "incomplete_expired": SubscriptionStatus.CANCELED,
    "canceled": SubscriptionStatus.CANCELED,
    "paused": SubscriptionStatus.CANCELED,
}
PRO_STATUSES = {"active", "trialing", "past_due"}

SUBSCRIPTION_EVENTS = {
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "customer.subscription.paused",
    "customer.subscription.resumed",
}

CURRENCY_SYMBOLS = {"usd": "$", "eur": "€", "gbp": "£", "pkr": "Rs "}


def _not_configured() -> ApiError:
    return ApiError(503, "SERVER", "Billing is not set up yet.")


def _provider_error() -> ApiError:
    return ApiError(502, "SERVER", "Could not reach the payment provider. Please try again.")


log = logging.getLogger(__name__)


def is_configured() -> bool:
    s = get_settings()
    return bool(s.stripe_secret_key and s.stripe_webhook_secret and s.stripe_price_pro)


def _stripe() -> ModuleType:
    """The Stripe SDK, imported on first use. 503 if billing isn't configured or the
    package is missing (`pip install -r requirements.txt`)."""
    if not is_configured():
        raise _not_configured()
    try:
        import stripe
    except ImportError:
        log.error("STRIPE_* settings are set but the stripe package is not installed.")
        raise _not_configured() from None
    return stripe


def check_setup() -> None:
    """Startup log line, so a half-done setup is visible without calling an endpoint."""
    if not is_configured():
        log.info("Billing disabled: set STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET and STRIPE_PRICE_PRO to enable it.")
        return
    try:
        import stripe  # noqa: F401
    except ImportError:
        log.error("Billing configured but the stripe package is not installed; checkout, portal and webhook will answer 503.")


def _api_key() -> str:
    return get_settings().stripe_secret_key


# --- Reads ---------------------------------------------------------------------------


def subscription_out(db: Session, business_id: uuid.UUID) -> SubscriptionOut:
    row = db.get(Subscription, business_id)
    if row is None:  # never upgraded
        return SubscriptionOut(plan=Plan.FREE, status=SubscriptionStatus.NONE, cancel_at_period_end=False, has_billing_account=False)
    return SubscriptionOut(
        plan=row.plan,
        status=row.status,
        price_label=row.price_label,
        current_period_end=row.current_period_end,
        cancel_at_period_end=row.cancel_at_period_end,
        has_billing_account=row.stripe_customer_id is not None,
    )


# --- Redirect sessions ---------------------------------------------------------------


def _frontend_url(return_path: str, **params: str) -> str:
    """Absolute frontend URL for a validated relative path, with extra query params."""
    parts = urlsplit(return_path)
    query = urlencode([*parse_qsl(parts.query), *params.items()])
    return get_settings().app_base_url + urlunsplit(("", "", parts.path, query, ""))


def create_checkout(db: Session, business: Business, email: str, return_path: str) -> str:
    stripe = _stripe()
    settings = get_settings()

    row = db.get(Subscription, business.id)
    if row is not None and row.plan == Plan.PRO:
        raise ApiError(409, "CONFLICT", "You are already on the Pro plan.")

    business_ref = {"business_id": str(business.id)}
    params: dict = {
        "mode": "subscription",
        "line_items": [{"price": settings.stripe_price_pro, "quantity": 1}],
        # Stripe fills {CHECKOUT_SESSION_ID} in itself, so it is appended unencoded.
        "success_url": _frontend_url(return_path, billing="success") + "&session_id={CHECKOUT_SESSION_ID}",
        "cancel_url": _frontend_url(return_path, billing="cancelled"),
        "client_reference_id": str(business.id),
        "metadata": business_ref,
        "subscription_data": {"metadata": business_ref},
    }
    if row is not None and row.stripe_customer_id:
        params["customer"] = row.stripe_customer_id  # resubscribe on the same billing account
    else:
        params["customer_email"] = business.email or email

    try:
        session = stripe.checkout.Session.create(api_key=_api_key(), **params)
    except stripe.StripeError:
        raise _provider_error() from None
    return session.url


def create_portal(db: Session, business: Business, return_path: str) -> str:
    stripe = _stripe()
    row = db.get(Subscription, business.id)
    if row is None or not row.stripe_customer_id:
        raise ApiError(409, "CONFLICT", "There is no billing account yet. Upgrade first.")
    try:
        session = stripe.billing_portal.Session.create(
            api_key=_api_key(), customer=row.stripe_customer_id, return_url=_frontend_url(return_path)
        )
    except stripe.StripeError:
        raise _provider_error() from None
    return session.url


# --- Webhook -------------------------------------------------------------------------


class InvalidWebhook(Exception):
    pass


def verify_event(payload: bytes, signature: str | None) -> dict:
    """Check the Stripe-Signature header and return the event as plain JSON."""
    stripe = _stripe()
    secret = get_settings().stripe_webhook_secret
    if not signature:
        raise InvalidWebhook("Missing Stripe-Signature header.")
    try:
        stripe.Webhook.construct_event(payload, signature, secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise InvalidWebhook(str(exc)) from None
    return json.loads(payload)


def _plain(obj) -> dict:
    """A StripeObject as a plain dict, independent of the SDK version."""
    return json.loads(str(obj))


def _fetch_subscription(subscription_id: str) -> dict:
    return _plain(_stripe().Subscription.retrieve(subscription_id, api_key=_api_key()))


def _timestamp(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value else None


def _price_label(price: dict) -> str | None:
    amount, currency = price.get("unit_amount"), (price.get("currency") or "").lower()
    if amount is None or not currency:
        return None
    value = f"{amount / 100:,.2f}".removesuffix(".00")
    symbol = CURRENCY_SYMBOLS.get(currency)
    text = f"{symbol}{value}" if symbol else f"{value} {currency.upper()}"
    interval = (price.get("recurring") or {}).get("interval")
    return f"{text} / {interval}" if interval else text


def _business_for(db: Session, sub: dict) -> uuid.UUID | None:
    raw = (sub.get("metadata") or {}).get("business_id")
    if raw:
        try:
            business_id = uuid.UUID(raw)
        except ValueError:
            business_id = None
        if business_id and db.get(Business, business_id) is not None:
            return business_id
    # Subscriptions created outside our Checkout: match on the known customer.
    return db.scalar(select(Subscription.business_id).where(Subscription.stripe_customer_id == sub.get("customer")))


def _apply_subscription(db: Session, sub: dict) -> None:
    business_id = _business_for(db, sub)
    if business_id is None:
        return  # not one of ours

    row = db.get(Subscription, business_id)
    if row is None:
        row = Subscription(business_id=business_id)
        db.add(row)
    elif row.stripe_subscription_id and row.stripe_subscription_id != sub["id"] and sub["status"] not in PRO_STATUSES:
        return  # an older, ended subscription must not overwrite the current one

    item = ((sub.get("items") or {}).get("data") or [{}])[0]
    price = item.get("price") or {}
    row.plan = Plan.PRO if sub["status"] in PRO_STATUSES else Plan.FREE
    row.status = STATUS_MAP.get(sub["status"], SubscriptionStatus.INCOMPLETE)
    row.stripe_customer_id = sub.get("customer")
    row.stripe_subscription_id = sub["id"]
    row.stripe_price_id = price.get("id")
    row.price_label = _price_label(price)
    # Newer Stripe API versions keep the billing period on the subscription item.
    row.current_period_end = _timestamp(sub.get("current_period_end") or item.get("current_period_end"))
    # The portal cancels with either cancel_at_period_end or a cancel_at date.
    row.cancel_at_period_end = bool(sub.get("cancel_at_period_end") or sub.get("cancel_at")) and sub["status"] != "canceled"


def handle_event(db: Session, event: dict) -> None:
    """Apply one verified event. Each event id is processed once (duplicates are no-ops),
    and the whole event commits or rolls back as one transaction, so Stripe's retry of a
    failed delivery is processed again from scratch."""
    claimed = db.scalar(
        insert(StripeEvent)
        .values(event_id=event["id"], type=event["type"])
        .on_conflict_do_nothing(index_elements=[StripeEvent.event_id])
        .returning(StripeEvent.event_id)
    )
    if claimed is None:
        db.rollback()
        return

    obj = event["data"]["object"]
    subscription_id = None
    if event["type"] in SUBSCRIPTION_EVENTS:
        subscription_id = obj["id"]
    elif event["type"] == "checkout.session.completed" and obj.get("mode") == "subscription":
        subscription_id = obj.get("subscription")

    if subscription_id:
        try:
            _apply_subscription(db, _fetch_subscription(subscription_id))
        except _stripe().StripeError:
            db.rollback()
            raise _provider_error() from None  # non-2xx: Stripe retries later

    db.execute(
        StripeEvent.__table__.update().where(StripeEvent.event_id == event["id"]).values(processed_at=now_utc())
    )
    db.commit()
