"""Paid Pro time. The only module that grants or ends Pro.

Pro is a paid-up period: `subscriptions.current_period_end`. A business is Pro while
that end (plus BILLING_GRACE_DAYS) is in the future, so an unpaid period lapses by itself
even if no job runs. Time is granted only by:
  - a payment a provider has confirmed server-side (verified webhook + re-fetch), or
  - a bank transfer the platform admin approved against the real bank statement.
A browser returning from a payment page never grants anything.
"""

import calendar
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.enums import PaymentMethod, PaymentStatus, Plan, SubscriptionStatus
from app.models import Payment, Subscription
from app.schemas.billing import PaymentOut, SubscriptionOut
from app.services.common import now_utc
from app.services.payments import audit


class BillingError(Exception):
    """A billing rule was broken (e.g. approving a payment twice). Message is operator-safe."""


def add_months(value: datetime, months: int = 1) -> datetime:
    """Same day next month, clamped to the month's last day (31 Jan -> 28/29 Feb)."""
    month_index = value.month - 1 + months
    year, month = value.year + month_index // 12, month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def rupees(paisa: int) -> float:
    return paisa / 100


def price_label(paisa: int | None = None) -> str:
    amount = (paisa if paisa is not None else get_settings().pro_amount_paisa) / 100
    return f"Rs {amount:,.2f}".removesuffix(".00") + " / month"


def _grace() -> timedelta:
    return timedelta(days=get_settings().billing_grace_days)


def is_pro(row: Subscription | None, now: datetime | None = None) -> bool:
    if row is None or row.plan != Plan.PRO:
        return False
    if row.current_period_end is None:  # rows from before periods were tracked
        return True
    return (now or now_utc()) < row.current_period_end + _grace()


def effective_plan(db: Session, business_id: uuid.UUID) -> Plan:
    return Plan.PRO if is_pro(db.get(Subscription, business_id)) else Plan.FREE


def locked_subscription(db: Session, business_id: uuid.UUID) -> Subscription:
    """The business's subscription row, created if missing, locked FOR UPDATE until commit,
    so two concurrent grants can't both start from the same period end."""
    db.execute(insert(Subscription).values(business_id=business_id).on_conflict_do_nothing(index_elements=["business_id"]))
    return db.scalars(
        select(Subscription).where(Subscription.business_id == business_id).with_for_update().execution_options(populate_existing=True)
    ).one()


def grant_month(db: Session, payment: Payment, *, actor: str, actor_label: str | None = None) -> datetime:
    """Mark the payment SUCCEEDED and extend Pro by one calendar month from the later of
    now and the current period end (paying early stacks). Caller commits."""
    if payment.status == PaymentStatus.SUCCEEDED:
        raise BillingError("This payment has already been applied.")
    now = now_utc()
    row = locked_subscription(db, payment.business_id)
    current_end = row.current_period_end if row.plan == Plan.PRO and row.current_period_end else None
    start = max(now, current_end) if current_end else now
    end = add_months(start)

    payment.status = PaymentStatus.SUCCEEDED
    payment.period_start, payment.period_end = start, end
    payment.failure_reason = None

    row.plan = Plan.PRO
    row.status = SubscriptionStatus.ACTIVE
    row.current_period_end = end
    row.provider = payment.method
    row.price_label = price_label(payment.amount_paisa)
    row.auto_renew = payment.method == PaymentMethod.SAFEPAY_RECURRING
    # Not auto-renewing: the card shows "Pro ends on …" rather than "Renews on …".
    row.cancel_at_period_end = not row.auto_renew

    audit.record(
        db, payment.business_id, "plan_extended", actor=actor, actor_label=actor_label, payment_id=payment.id,
        details={"method": payment.method.value, "period_start": start.isoformat(), "period_end": end.isoformat(),
                 "amount_paisa": payment.amount_paisa},
    )
    return end


def expire(db: Session, row: Subscription) -> None:
    """End Pro for a period that lapsed past its grace. Caller commits."""
    row.plan = Plan.FREE
    row.status = SubscriptionStatus.CANCELED
    row.auto_renew = False
    row.cancel_at_period_end = False
    audit.record(db, row.business_id, "plan_expired", actor="SYSTEM",
                 details={"period_end": row.current_period_end.isoformat() if row.current_period_end else None})


def payment_out(p: Payment) -> PaymentOut:
    return PaymentOut(
        id=p.id, method=p.method, status=p.status, amount=rupees(p.amount_paisa), currency=p.currency,
        period_start=p.period_start, period_end=p.period_end, transaction_reference=p.transaction_reference,
        paid_on=p.paid_on, reason=p.failure_reason, reviewed_at=p.reviewed_at, created_at=p.created_at,
    )


def pending_bank_transfer(db: Session, business_id: uuid.UUID) -> Payment | None:
    return db.scalars(
        select(Payment).where(
            Payment.business_id == business_id,
            Payment.method == PaymentMethod.BANK_TRANSFER,
            Payment.status == PaymentStatus.PENDING_REVIEW,
        )
    ).first()


def subscription_out(db: Session, business_id: uuid.UUID) -> SubscriptionOut:
    row = db.get(Subscription, business_id)
    pending = pending_bank_transfer(db, business_id)
    pending_out = payment_out(pending) if pending else None
    if row is None or row.plan != Plan.PRO:
        return SubscriptionOut(
            plan=Plan.FREE, status=row.status if row else SubscriptionStatus.NONE, cancel_at_period_end=False,
            has_billing_account=False, method=row.provider if row else None, pending_payment=pending_out,
        )

    now = now_utc()
    status = row.status
    if row.current_period_end is not None and now >= row.current_period_end:
        # Lapsed: in grace it is still Pro but due; after grace it is over (even before
        # `billing daily` has written that down).
        status = SubscriptionStatus.PAST_DUE if is_pro(row, now) else SubscriptionStatus.CANCELED
    return SubscriptionOut(
        plan=Plan.PRO if is_pro(row, now) else Plan.FREE,
        status=status,
        price_label=row.price_label,
        current_period_end=row.current_period_end,
        cancel_at_period_end=row.cancel_at_period_end,
        has_billing_account=False,  # no provider-hosted billing portal (Safepay has none documented)
        method=row.provider,
        auto_renew=row.auto_renew,
        pending_payment=pending_out,
    )


def list_payments(db: Session, business_id: uuid.UUID, limit: int = 50) -> list[PaymentOut]:
    rows = db.scalars(
        select(Payment).where(Payment.business_id == business_id).order_by(Payment.created_at.desc()).limit(limit)
    )
    return [payment_out(p) for p in rows]
