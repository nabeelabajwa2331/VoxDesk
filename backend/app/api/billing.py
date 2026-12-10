from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import require_roles
from app.api.errors import ApiError
from app.db import get_db
from app.db.enums import UserRole
from app.db.session import new_session
from app.schemas.billing import (
    BankDetailsOut,
    BankTransferIn,
    CheckoutIn,
    PaymentOut,
    PlanOptionOut,
    PlansOut,
    PortalIn,
    RedirectOut,
    SubscriptionOut,
)
from app.services import billing  # legacy Stripe integration (inactive; removed after Safepay is tested)
from app.services.auth import AuthContext
from app.services.payments import bank_transfer, checkout, entitlement, plans

router = APIRouter(prefix="/billing", tags=["billing"])

# Billing is the owner's alone; every query below is scoped to ctx.business_id.
owner_only = require_roles(UserRole.OWNER)


@router.get("/subscription", response_model=SubscriptionOut)
def get_subscription(ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> SubscriptionOut:
    return entitlement.subscription_out(db, ctx.business_id)


@router.get("/plans", response_model=PlansOut)
def get_plans(ctx: AuthContext = Depends(owner_only)) -> PlansOut:
    """Plans and extra-minute price (set on the server), for the plan picker."""
    return PlansOut(
        plans=[
            PlanOptionOut(plan=p, name=plans.PLAN_NAMES[p], minutes=plans.PLAN_MINUTES[p], price=plans.plan_price_paisa(p) / 100)
            for p in plans.paid_plans()
        ],
        extra_minute_price=plans.extra_minutes_price_paisa(1) / 100,
        min_extra_minutes=plans.MIN_EXTRA_MINUTES,
        max_extra_minutes=plans.MAX_EXTRA_MINUTES,
        trial_minutes=plans.TRIAL_MINUTES,
    )


@router.get("/payments", response_model=list[PaymentOut])
def list_payments(ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> list[PaymentOut]:
    return entitlement.list_payments(db, ctx.business_id)


@router.post("/checkout-session", response_model=RedirectOut)
def checkout_session(body: CheckoutIn, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> RedirectOut:
    return RedirectOut(url=checkout.start_checkout(db, ctx, body.method, body.return_path))


@router.get("/bank-details", response_model=BankDetailsOut)
def get_bank_details(ctx: AuthContext = Depends(owner_only)) -> BankDetailsOut:
    return bank_transfer.bank_details(ctx.business_id)


@router.post("/bank-transfers", response_model=PaymentOut, status_code=201)
def submit_bank_transfer(body: BankTransferIn, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> PaymentOut:
    return entitlement.payment_out(bank_transfer.submit(db, ctx, body))


@router.post("/portal-session", response_model=RedirectOut)
def portal_session(body: PortalIn, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> RedirectOut:
    """Legacy Stripe Customer Portal; the frontend no longer calls it."""
    return RedirectOut(url=billing.create_portal(db, ctx.business, body.return_path))


def _process(event: dict) -> None:
    with new_session() as db:
        billing.handle_event(db, event)


@router.post("/webhook", include_in_schema=False)
async def stripe_webhook(request: Request) -> dict:
    """Legacy Stripe webhook (answers 503 while STRIPE_* is unset). Called by Stripe, not the browser: no cookie, authenticated by the signature over
    the raw body. It sends no Origin header, so the CSRF origin guard lets it through."""
    payload = await request.body()
    try:
        event = billing.verify_event(payload, request.headers.get("stripe-signature"))
    except billing.InvalidWebhook as exc:
        raise ApiError(400, "VALIDATION", f"Invalid webhook: {exc}") from None
    await run_in_threadpool(_process, event)
    return {"received": True}
