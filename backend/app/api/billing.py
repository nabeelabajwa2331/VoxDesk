from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import require_roles
from app.api.errors import ApiError
from app.db import get_db
from app.db.enums import UserRole
from app.db.session import new_session
from app.schemas.billing import CheckoutIn, PortalIn, RedirectOut, SubscriptionOut
from app.services import billing
from app.services.auth import AuthContext

router = APIRouter(prefix="/billing", tags=["billing"])

owner_only = require_roles(UserRole.OWNER)


@router.get("/subscription", response_model=SubscriptionOut)
def get_subscription(ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> SubscriptionOut:
    return billing.subscription_out(db, ctx.business_id)


@router.post("/checkout-session", response_model=RedirectOut)
def checkout_session(body: CheckoutIn, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> RedirectOut:
    return RedirectOut(url=billing.create_checkout(db, ctx.business, ctx.user.email, body.return_path))


@router.post("/portal-session", response_model=RedirectOut)
def portal_session(body: PortalIn, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> RedirectOut:
    return RedirectOut(url=billing.create_portal(db, ctx.business, body.return_path))


def _process(event: dict) -> None:
    with new_session() as db:
        billing.handle_event(db, event)


@router.post("/webhook", include_in_schema=False)
async def stripe_webhook(request: Request) -> dict:
    """Called by Stripe, not the browser: no cookie, authenticated by the signature over
    the raw body. It sends no Origin header, so the CSRF origin guard lets it through."""
    payload = await request.body()
    try:
        event = billing.verify_event(payload, request.headers.get("stripe-signature"))
    except billing.InvalidWebhook as exc:
        raise ApiError(400, "VALIDATION", f"Invalid webhook: {exc}") from None
    await run_in_threadpool(_process, event)
    return {"received": True}
