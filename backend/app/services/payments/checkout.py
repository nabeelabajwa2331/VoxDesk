"""Card checkout through a payment provider.

Safepay is connected in step B, once a sandbox account exists and the undocumented points
(checkout URL path, webhook signature input, event id field) are confirmed against it.
Until then card checkout answers 503 and owners can pay by bank transfer.
"""

from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.core.config import get_settings
from app.db.enums import PaymentMethod
from app.services.auth import AuthContext
from app.services.payments.entitlement import is_paid
from app.models import Subscription


def card_enabled() -> bool:
    s = get_settings()
    return bool(s.safepay_api_key and s.safepay_secret_key and s.safepay_webhook_secret)


def start_checkout(db: Session, ctx: AuthContext, method: PaymentMethod, return_path: str) -> str:
    if method == PaymentMethod.SAFEPAY_RECURRING:
        row = db.get(Subscription, ctx.business_id)
        if row is not None and row.auto_renew and is_paid(row):
            raise ApiError(409, "CONFLICT", "Auto-renew is already on.")
        raise ApiError(503, "SERVER", "Automatic monthly payments are not available yet.")
    if not card_enabled():
        raise ApiError(503, "SERVER", "Card payments are not set up yet. You can pay by bank transfer.")
    # Step B: create a CREATED Payment, start the Safepay tracker, return its checkout URL.
    raise ApiError(503, "SERVER", "Card payments are not available yet. You can pay by bank transfer.")
