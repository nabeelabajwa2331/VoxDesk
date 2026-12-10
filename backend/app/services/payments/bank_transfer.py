"""Manual bank transfer: the owner transfers the price of a plan month or of extra minutes to
the configured account and reports the bank's transaction reference; the platform admin
checks the actual bank statement and approves or rejects it from the CLI. Submitting alone
never grants anything, and no screenshot or other owner-supplied evidence counts as proof
of payment."""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ApiError, validation
from app.core.config import get_settings
from app.db.enums import PaymentMethod, PaymentPurpose, PaymentStatus
from app.models import Business, Payment
from app.schemas.billing import BankDetailsOut, BankTransferIn
from app.services.auth import AuthContext
from app.services.common import now_utc
from app.services.payments import audit
from app.services import minutes as minutes_service
from app.services.payments import plans
from app.services.payments.entitlement import BillingError, grant_month
from app.services.payments.notify import notify_owners

MAX_TRANSFER_AGE_DAYS = 60

DUPLICATES = {
    "uq_payments_open_bank_transfer_business_id": "A bank transfer is already waiting for review. You'll be notified once it's checked.",
    "uq_payments_bank_transaction_reference": "This transaction reference has already been submitted.",
}


def is_enabled() -> bool:
    s = get_settings()
    return bool(s.bank_account_title and (s.bank_iban or s.bank_account_number))


def reference_code(business_id: uuid.UUID) -> str:
    """Short code the owner quotes in the transfer description, e.g. VDX-3F2A9C1B."""
    return f"VDX-{business_id.hex[:8].upper()}"


def bank_details(business_id: uuid.UUID) -> BankDetailsOut:
    if not is_enabled():
        raise ApiError(503, "SERVER", "Bank transfer is not set up yet.")
    s = get_settings()
    return BankDetailsOut(
        account_title=s.bank_account_title,
        bank_name=s.bank_name,
        iban=s.bank_iban or None,
        account_number=s.bank_account_number or None,
        currency="PKR",
        reference=reference_code(business_id),
    )


def submit(db: Session, ctx: AuthContext, body: BankTransferIn) -> Payment:
    """Record the owner's transfer as PENDING_REVIEW. Commits."""
    if not is_enabled():
        raise ApiError(503, "SERVER", "Bank transfer is not set up yet.")
    today = datetime.now(ZoneInfo(ctx.business.time_zone)).date()
    if body.paid_on > today:
        raise validation("Please fix the highlighted fields.", {"paidOn": "The transfer date can't be in the future."})
    if body.paid_on < today - timedelta(days=MAX_TRANSFER_AGE_DAYS):
        raise validation("Please fix the highlighted fields.", {"paidOn": f"Submit transfers made in the last {MAX_TRANSFER_AGE_DAYS} days."})

    if body.purpose == PaymentPurpose.PLAN:
        amount = plans.plan_price_paisa(body.plan)
    else:
        amount = plans.extra_minutes_price_paisa(body.minutes)
    payment = Payment(
        business_id=ctx.business_id,
        method=PaymentMethod.BANK_TRANSFER,
        status=PaymentStatus.PENDING_REVIEW,
        amount_paisa=amount,
        purpose=body.purpose,
        plan=body.plan,
        minutes=body.minutes,
        currency="PKR",
        transaction_reference=body.transaction_reference,
        payer_name=body.payer_name,
        payer_bank=body.payer_bank,
        paid_on=body.paid_on,
        submitted_by_user_id=ctx.user.id,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        raise ApiError(409, "CONFLICT", DUPLICATES.get(constraint, "This transfer could not be recorded.")) from None
    audit.record(
        db, ctx.business_id, "bank_transfer_submitted", actor="OWNER", actor_user_id=ctx.user.id, payment_id=payment.id,
        details={"transaction_reference": body.transaction_reference, "paid_on": body.paid_on.isoformat(), "payer_bank": body.payer_bank,
                 "item": describe(payment), "amount_paisa": amount},
    )
    db.commit()
    return payment


# --- Admin (CLI) ----------------------------------------------------------------------


def list_pending(db: Session) -> list[tuple[Payment, str]]:
    rows = db.execute(
        select(Payment, Business.name)
        .join(Business, Business.id == Payment.business_id)
        .where(Payment.method == PaymentMethod.BANK_TRANSFER, Payment.status == PaymentStatus.PENDING_REVIEW)
        .order_by(Payment.created_at)
    )
    return [(p, name) for p, name in rows]


def _locked_for_review(db: Session, payment_id: uuid.UUID) -> Payment:
    # populate_existing: re-read the locked row even if this session already loaded it.
    payment = db.scalars(
        select(Payment).where(Payment.id == payment_id).with_for_update().execution_options(populate_existing=True)
    ).first()
    if payment is None:
        raise BillingError("No payment with that id.")
    if payment.method != PaymentMethod.BANK_TRANSFER:
        raise BillingError("Only bank transfers are reviewed by hand.")
    if payment.status != PaymentStatus.PENDING_REVIEW:
        raise BillingError(f"This payment is {payment.status.value}, not waiting for review.")
    return payment


def describe(payment: Payment) -> str:
    """e.g. 'Pro plan (1 month)' or '200 extra minutes'."""
    if payment.purpose == PaymentPurpose.MINUTES:
        return f"{payment.minutes:,} extra minutes"
    return f"{plans.PLAN_NAMES[payment.plan]} plan (1 month)"


def approve(db: Session, payment_id: uuid.UUID, admin: str, note: str | None = None) -> datetime | None:
    """Admin confirmed the money arrived: grant the plan month or the minutes. Commits.
    Returns the plan's new period end (None for minutes)."""
    payment = _locked_for_review(db, payment_id)
    if payment.purpose == PaymentPurpose.MINUTES:
        payment.status = PaymentStatus.SUCCEEDED
        payment.failure_reason = None
        minutes_service.add_purchase(db, payment)
        end = None
        message = f"We received your payment (ref {payment.transaction_reference}). {payment.minutes:,} extra minutes were added."
    else:
        end = grant_month(db, payment, actor="ADMIN", actor_label=admin)
        name = plans.PLAN_NAMES[payment.plan]
        message = f"We received your payment (ref {payment.transaction_reference}). Your {name} plan is paid until {end:%d %b %Y}."
    payment.reviewed_by, payment.reviewed_at, payment.review_note = admin, now_utc(), note
    audit.record(db, payment.business_id, "bank_transfer_approved", actor="ADMIN", actor_label=admin, payment_id=payment.id,
                 details={"note": note, "item": describe(payment)} if note else {"item": describe(payment)})
    notify_owners(db, payment.business_id, "Bank transfer confirmed", message)
    db.commit()
    return end


def reject(db: Session, payment_id: uuid.UUID, admin: str, reason: str) -> None:
    """Admin could not match the transfer: the plan is unchanged. Commits."""
    reason = reason.strip()
    if not reason:
        raise BillingError("Give the owner a reason for the rejection.")
    payment = _locked_for_review(db, payment_id)
    payment.status = PaymentStatus.REJECTED
    payment.failure_reason = reason
    payment.reviewed_by, payment.reviewed_at = admin, now_utc()
    audit.record(db, payment.business_id, "bank_transfer_rejected", actor="ADMIN", actor_label=admin, payment_id=payment.id,
                 details={"reason": reason})
    notify_owners(
        db, payment.business_id, "Bank transfer not confirmed",
        f"We couldn't match your transfer (ref {payment.transaction_reference}): {reason}",
    )
    db.commit()


def paid_on_display(d: date | None) -> str:
    return d.isoformat() if d else "-"
