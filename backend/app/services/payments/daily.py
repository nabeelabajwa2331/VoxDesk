"""Time-based billing work, run once a day by `python -m app.cli billing daily` (cron / Task
Scheduler). Safe to run any number of times: each step only acts on rows not yet handled.

Expiry doesn't depend on this job (entitlement checks the period end on every request);
the job records it, tells the owner, sends renewal reminders and closes abandoned checkouts.
"""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.enums import PAID_PLANS, PaymentStatus
from app.models import Payment, Subscription
from app.services.common import now_utc
from app.services.payments.entitlement import expire
from app.services.payments.notify import notify_owners
from app.services.payments.plans import PLAN_NAMES

ABANDONED_CHECKOUT_AFTER = timedelta(hours=24)


@dataclass
class DailyResult:
    reminders: int = 0
    expired: int = 0
    abandoned_checkouts: int = 0


def run_daily(db: Session) -> DailyResult:
    s = get_settings()
    now = now_utc()
    result = DailyResult()

    # 1. Renewal reminders for periods that won't renew by themselves, once per period.
    due = db.scalars(
        select(Subscription).where(
            Subscription.plan.in_(PAID_PLANS),
            Subscription.auto_renew.is_(False),
            Subscription.current_period_end > now,
            Subscription.current_period_end <= now + timedelta(days=s.renewal_reminder_days),
            Subscription.renewal_reminder_sent_for.is_distinct_from(Subscription.current_period_end),
        ).with_for_update(skip_locked=True)
    ).all()
    for row in due:
        notify_owners(
            db, row.business_id, "Plan renewal due",
            f"Your {PLAN_NAMES[row.plan]} plan ends on {row.current_period_end:%d %b %Y}. Pay by card or bank transfer to keep your AI minutes and paid features.",
        )
        row.renewal_reminder_sent_for = row.current_period_end
        result.reminders += 1
    db.commit()

    # 2. Periods past their grace: record the downgrade and tell the owner.
    lapsed = db.scalars(
        select(Subscription).where(
            Subscription.plan.in_(PAID_PLANS),
            Subscription.current_period_end.is_not(None),
            Subscription.current_period_end + timedelta(days=s.billing_grace_days) <= now,
        ).with_for_update(skip_locked=True)
    ).all()
    for row in lapsed:
        name = PLAN_NAMES[row.plan]
        expire(db, row)
        notify_owners(db, row.business_id, f"{name} plan ended", f"Your {name} plan has ended. Choose a plan in Settings to turn its minutes and features back on.")
        result.expired += 1
    db.commit()

    # 3. Card checkouts started but never paid.
    result.abandoned_checkouts = db.execute(
        update(Payment)
        .where(Payment.status == PaymentStatus.CREATED, Payment.created_at < now - ABANDONED_CHECKOUT_AFTER)
        .values(status=PaymentStatus.EXPIRED)
    ).rowcount
    db.commit()
    return result
