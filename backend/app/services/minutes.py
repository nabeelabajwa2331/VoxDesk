"""AI receptionist minutes: what a business has left, and charging each call.

- A paid plan includes monthly minutes (Starter 300, Pro 500, Professional 1000) for the
  period its payment covers. They don't carry over.
- Extra minutes (the one-time trial, purchases, admin adjustments) live in `minute_grants`
  and never expire.
- A call is charged once, when it ends, per second: plan minutes first, then extra
  minutes. Seconds beyond both are recorded as unbilled (the call was cut short to a
  message, see voice_agent) and never make a balance negative.
- Calls are counted against the period they end in (when they're charged).

Charging locks the business's subscription row, so two calls ending together can't both
spend the same last minutes.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.enums import PAID_PLANS, MinuteGrantKind, PaymentPurpose, PaymentStatus, Plan
from app.models import Business, Call, MinuteGrant, Payment, Subscription
from app.services.common import now_utc
from app.services.payments import audit
from app.services.payments.entitlement import add_months, is_paid, locked_subscription
from app.services.payments.notify import notify_owners
from app.services.payments.plans import PLAN_MINUTES, PLAN_NAMES, TRIAL_MINUTES

# Less than this left: the AI only takes a message (a booking conversation needs longer).
MESSAGE_ONLY_BELOW_SECONDS = 30
LOW_BALANCE_SHARE = 0.2  # warn the owner when the plan's minutes drop to 20%


@dataclass(frozen=True)
class Balance:
    plan: Plan  # the plan whose minutes apply now (FREE if none)
    period_start: datetime | None
    period_end: datetime | None
    plan_included: int  # seconds
    plan_used: int
    extra_left: int

    @property
    def plan_left(self) -> int:
        return max(0, self.plan_included - self.plan_used)

    @property
    def remaining(self) -> int:
        return self.plan_left + self.extra_left


def _plan_period(db: Session, business_id: uuid.UUID, at: datetime) -> tuple[Plan, datetime | None, datetime | None]:
    """The paid plan period containing `at`, from the payment that bought it."""
    payment = db.scalars(
        select(Payment)
        .where(
            Payment.business_id == business_id,
            Payment.status == PaymentStatus.SUCCEEDED,
            Payment.purpose == PaymentPurpose.PLAN,
            Payment.period_start <= at,
            Payment.period_end > at,
        )
        .order_by(Payment.period_start.desc())
    ).first()
    if payment is not None and payment.plan in PAID_PLANS:
        return payment.plan, payment.period_start, payment.period_end
    row = db.get(Subscription, business_id)
    if row is not None and row.plan in PAID_PLANS and row.current_period_end is None and is_paid(row):
        # Plan set before periods were tracked (legacy Stripe rows): use the calendar month.
        start = at.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return row.plan, start, add_months(start)
    return Plan.FREE, None, None


def balance(db: Session, business_id: uuid.UUID, at: datetime | None = None) -> Balance:
    at = at or now_utc()
    plan, start, end = _plan_period(db, business_id, at)
    included = PLAN_MINUTES.get(plan, 0) * 60
    used = 0
    if start is not None:
        used = db.scalar(
            select(func.coalesce(func.sum(Call.plan_seconds), 0)).where(
                Call.business_id == business_id, Call.billed_at >= start, Call.billed_at < end
            )
        )
    granted = db.scalar(select(func.coalesce(func.sum(MinuteGrant.seconds), 0)).where(MinuteGrant.business_id == business_id))
    spent = db.scalar(select(func.coalesce(func.sum(Call.extra_seconds), 0)).where(Call.business_id == business_id))
    return Balance(plan=plan, period_start=start, period_end=end, plan_included=included, plan_used=used, extra_left=max(0, granted - spent))


def call_allowance(db: Session, business_id: uuid.UUID) -> tuple[int, bool]:
    """(seconds the AI may talk normally, message_only) for a call starting now."""
    left = balance(db, business_id).remaining
    return left, left < MESSAGE_ONLY_BELOW_SECONDS


def charge_call(db: Session, call: Call) -> None:
    """Charge a finished call (once). Caller commits."""
    if call.billed_at is not None:
        return
    locked_subscription(db, call.business_id)  # serialises charges per business until commit
    seconds = max(0, call.duration_seconds or 0)
    now = now_utc()
    before = balance(db, call.business_id, at=now)
    from_plan = min(seconds, before.plan_left)
    from_extra = min(seconds - from_plan, before.extra_left)
    call.plan_seconds, call.extra_seconds = from_plan, from_extra
    call.unbilled_seconds = seconds - from_plan - from_extra
    call.billed_at = now

    left_after = before.remaining - from_plan - from_extra
    low_mark = int(before.plan_included * LOW_BALANCE_SHARE)
    if before.remaining > 0 and left_after <= 0:
        notify_owners(
            db, call.business_id, "AI receptionist minutes used up",
            "Your AI receptionist now only takes messages. Buy extra minutes or choose a plan in Settings to turn booking back on.",
        )
    elif low_mark and before.remaining > low_mark >= left_after:
        notify_owners(
            db, call.business_id, "AI receptionist minutes running low",
            f"About {left_after // 60} minutes left this month. Buy extra minutes in Settings so calls aren't cut short.",
        )


def grant_trial(db: Session, business_id: uuid.UUID) -> None:
    """The one-time free trial for a new business (a second call does nothing). Caller commits."""
    db.execute(
        insert(MinuteGrant)
        .values(business_id=business_id, kind=MinuteGrantKind.TRIAL, seconds=TRIAL_MINUTES * 60, note="Free trial")
        .on_conflict_do_nothing(index_elements=["business_id"], index_where=text("kind = 'TRIAL'"))
    )


def add_purchase(db: Session, payment: Payment) -> None:
    """Extra minutes a succeeded MINUTES payment bought. Caller commits."""
    db.add(MinuteGrant(business_id=payment.business_id, kind=MinuteGrantKind.PURCHASE, seconds=payment.minutes * 60, payment_id=payment.id))


def adjust(db: Session, business_id: uuid.UUID, minutes: int, note: str, admin: str) -> Balance:
    """Platform admin gives (or, negative, takes back) extra minutes. Commits."""
    if minutes == 0:
        raise ValueError("Give a non-zero number of minutes.")
    if not note.strip():
        raise ValueError("Give a reason (it is kept in the billing audit log).")
    if db.get(Business, business_id) is None:
        raise ValueError("No business with that id.")
    locked_subscription(db, business_id)
    if minutes < 0 and balance(db, business_id).extra_left < -minutes * 60:
        raise ValueError("That is more than the business's extra minutes.")
    db.add(MinuteGrant(business_id=business_id, kind=MinuteGrantKind.ADJUSTMENT, seconds=minutes * 60, note=note.strip()))
    audit.record(db, business_id, "minutes_adjusted", actor="ADMIN", actor_label=admin, details={"minutes": minutes, "note": note.strip()})
    db.commit()
    return balance(db, business_id)


@dataclass(frozen=True)
class UsageRow:
    business: str
    plan: str
    calls: int
    plan_minutes: float
    extra_minutes: float
    unbilled_minutes: float
    revenue_paisa: int

    @property
    def minutes(self) -> float:
        return self.plan_minutes + self.extra_minutes + self.unbilled_minutes


def usage_report(db: Session, start: datetime, end: datetime) -> list[UsageRow]:
    """Minutes used and money received per business for calls/payments in [start, end)."""
    usage = {
        r.business_id: r
        for r in db.execute(
            select(
                Call.business_id,
                func.count().label("calls"),
                func.sum(Call.plan_seconds).label("plan"),
                func.sum(Call.extra_seconds).label("extra"),
                func.sum(Call.unbilled_seconds).label("unbilled"),
            )
            .where(Call.billed_at >= start, Call.billed_at < end)
            .group_by(Call.business_id)
        )
    }
    paid_at = func.coalesce(Payment.reviewed_at, Payment.period_start, Payment.created_at)
    revenue = dict(
        db.execute(
            select(Payment.business_id, func.sum(Payment.amount_paisa))
            .where(Payment.status == PaymentStatus.SUCCEEDED, paid_at >= start, paid_at < end)
            .group_by(Payment.business_id)
        ).all()
    )
    rows = []
    for business in db.scalars(select(Business).where(Business.id.in_(set(usage) | set(revenue))).order_by(Business.name)):
        u = usage.get(business.id)
        rows.append(
            UsageRow(
                business=business.name,
                plan=PLAN_NAMES[balance(db, business.id).plan],
                calls=u.calls if u else 0,
                plan_minutes=(u.plan or 0) / 60 if u else 0.0,
                extra_minutes=(u.extra or 0) / 60 if u else 0.0,
                unbilled_minutes=(u.unbilled or 0) / 60 if u else 0.0,
                revenue_paisa=int(revenue.get(business.id) or 0),
            )
        )
    return rows
