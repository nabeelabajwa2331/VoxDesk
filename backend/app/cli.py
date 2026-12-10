"""Admin commands. There is no public sign-up, so accounts are created here.

    .venv\\Scripts\\python -m app.cli create-owner --business "Maison Studio" --name "Sara Malik" --email sara@example.com
    .venv\\Scripts\\python -m app.cli add-member --business-id <uuid> --role RECEPTIONIST --name "Ali Khan" --email ali@example.com
    .venv\\Scripts\\python -m app.cli add-member --business-id <uuid> --role STAFF --staff-id <uuid> --name "Hina" --email hina@example.com
    .venv\\Scripts\\python -m app.cli payments pending
    .venv\\Scripts\\python -m app.cli payments approve <payment-id> --admin "Hadia"
    .venv\\Scripts\\python -m app.cli payments reject <payment-id> --admin "Hadia" --reason "No matching transfer on the statement"
    .venv\\Scripts\\python -m app.cli billing daily
    .venv\\Scripts\\python -m app.cli minutes show <business-id>
    .venv\\Scripts\\python -m app.cli minutes grant <business-id> 30 --admin "Hadia" --reason "Call dropped"
    .venv\\Scripts\\python -m app.cli usage report --month 2026-12

Passwords are prompted for twice without echo, or read from stdin with --password-stdin
(for scripts). They are never taken as arguments, which would leak them into shell
history and the process list, and they are never printed.
"""

import argparse
import getpass
import re
import sys
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.db import new_session
from app.db.enums import UserRole
from app.models import Business, BusinessMembership, Staff, User
from app.services.common import now_utc
from app.services.onboarding import create_business_with_owner

MAX_PASSWORD_LENGTH = 1024  # same limit as LoginIn, so every password created here can sign in
EMAIL = re.compile(r"^\S+@\S+\.\S+$")  # same rule as app/schemas/common.py

# Unique constraints meaning "already exists" (names follow NAMING_CONVENTION in app/db/base.py).
DUPLICATE_MESSAGES = {
    "uq_users_email": "A user with this email already exists.",
    "uq_business_memberships_business_id_user_id": "This user is already a member of that business.",
    "uq_business_memberships_staff_id": "That staff member already has a login.",
}


class CliError(Exception):
    """A message for the operator, printed without a traceback."""


def _normalize_email(raw: str) -> str:
    email = raw.strip().lower()
    if len(email) > 320 or not EMAIL.match(email):
        raise CliError("Enter a valid email address.")
    return email


def _required_text(raw: str | None, what: str, max_len: int = 120) -> str:
    value = (raw or "").strip()
    if not value or len(value) > max_len:
        raise CliError(f"{what} is required (at most {max_len} characters).")
    return value


def _optional_phone(raw: str | None) -> str | None:
    return (raw or "").strip() or None


def _check_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CliError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise CliError(f"Password must be at most {MAX_PASSWORD_LENGTH} characters.")
    return password


def _read_password(args: argparse.Namespace, label: str) -> str:
    if args.password_stdin:
        # One line; only the line ending is stripped, so spaces inside the password are kept.
        return _check_password(sys.stdin.readline().rstrip("\r\n"))
    if not sys.stdin.isatty():
        raise CliError("No terminal to prompt for a password; pipe it in with --password-stdin.")
    password = _check_password(getpass.getpass(f"Password for {label}: "))
    if getpass.getpass("Repeat the password: ") != password:
        raise CliError("The passwords do not match.")
    return password


def _save(db: Session) -> None:
    """Flush and commit. A unique-constraint race becomes a clean message instead of a
    traceback (which would print the SQL parameters, including the password hash)."""
    try:
        db.flush()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        message = DUPLICATE_MESSAGES.get(constraint, "The account could not be saved: it conflicts with existing data.")
        raise CliError(message) from None


def _find_user(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(User.email == email)).first()  # citext: case-insensitive


def create_owner(args: argparse.Namespace) -> int:
    """Create a new business (tenant) together with its first OWNER account."""
    try:
        email = _normalize_email(args.email)
        name = _required_text(args.name, "Name")
        business_name = _required_text(args.business, "Business name")
        try:
            ZoneInfo(args.time_zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise CliError(f"Unknown time zone: {args.time_zone}") from None
        currency = args.currency.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise CliError("Currency must be a 3-letter ISO code, such as PKR or USD.")

        with new_session() as db:
            # Checked before the prompt so a duplicate doesn't waste it; _save covers races.
            if _find_user(db, email) is not None:
                raise CliError(DUPLICATE_MESSAGES["uq_users_email"])
            password = _read_password(args, email)

            # Same code path as the website sign-up; created by the admin, so already verified.
            try:
                business, _, _ = create_business_with_owner(
                    db, business_name=business_name, owner_name=name, email=email, password=password,
                    phone=_optional_phone(args.phone), time_zone=args.time_zone, currency=currency, verified=True,
                )
            except IntegrityError:
                db.rollback()
                raise CliError(DUPLICATE_MESSAGES["uq_users_email"]) from None
            _save(db)
            business_id = business.id
    except CliError as exc:
        print(exc, file=sys.stderr)
        return 1

    print(f"Created business {business_id} and owner {email}.")
    return 0


def _save_user_then(db: Session, membership) -> None:
    """Insert the pending user (so it has an id), then the membership, as one transaction.
    Any duplicate rolls the whole thing back, business included."""
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        raise CliError(DUPLICATE_MESSAGES.get(constraint, DUPLICATE_MESSAGES["uq_users_email"])) from None
    db.add(membership())
    _save(db)


def add_member(args: argparse.Namespace) -> int:
    """Give a person a login in an existing business. Users are global (one email, one
    account), so an existing user only gets the new membership and keeps their password."""
    role = UserRole(args.role)
    try:
        email = _normalize_email(args.email)
        try:
            business_id = uuid.UUID(args.business_id)
            staff_id = uuid.UUID(args.staff_id) if args.staff_id else None
        except ValueError:
            raise CliError("--business-id and --staff-id must be UUIDs.") from None
        if (role == UserRole.STAFF) != (staff_id is not None):
            raise CliError("--staff-id is required for STAFF and only allowed for STAFF.")

        with new_session() as db:
            if db.get(Business, business_id) is None:
                raise CliError("No business with that id.")
            if staff_id is not None:
                staff = db.get(Staff, staff_id)
                # One message for both cases, like the API's 404s: no hint about other tenants.
                if staff is None or staff.business_id != business_id:
                    raise CliError("No staff member with that id in this business.")
                if not staff.is_active:
                    raise CliError("That staff member is inactive.")
                if db.scalars(select(BusinessMembership.id).where(BusinessMembership.staff_id == staff_id)).first():
                    raise CliError(DUPLICATE_MESSAGES["uq_business_memberships_staff_id"])

            user = _find_user(db, email)
            created = user is None
            if created:
                name = _required_text(args.name, "--name (needed for a new user)")
                password = _read_password(args, email)
                # Created by the admin, so treated as verified (email invitations are the normal way).
                user = User(email=email, name=name, phone=_optional_phone(args.phone), password_hash=hash_password(password),
                            email_verified_at=now_utc())
                db.add(user)
            else:
                # Existing account: never prompt for or change its password.
                member = select(BusinessMembership.id).where(
                    BusinessMembership.business_id == business_id, BusinessMembership.user_id == user.id
                )
                if db.scalars(member).first():
                    raise CliError(DUPLICATE_MESSAGES["uq_business_memberships_business_id_user_id"])

            _save_user_then(
                db, lambda: BusinessMembership(business_id=business_id, user_id=user.id, role=role, staff_id=staff_id)
            )
    except CliError as exc:
        print(exc, file=sys.stderr)
        return 1

    what = "Created user" if created else "Added existing user"
    print(f"{what} {email} as {role.value} in business {business_id}.")
    return 0


# --- Billing admin ---------------------------------------------------------------------
# The platform admin checks each bank transfer against the real bank statement before
# approving it. Approving is the only way a bank transfer grants a plan or minutes.


def _payment_lines(payment, business_name: str) -> list[str]:
    from app.services.payments.bank_transfer import describe
    from app.services.payments.entitlement import rupees

    return [
        f"Payment     {payment.id}",
        f"Business    {business_name} ({payment.business_id})",
        f"Buys        {describe(payment)}",
        f"Status      {payment.status.value}",
        f"Amount due  Rs {rupees(payment.amount_paisa):,.0f} {payment.currency}",
        f"Reference   {payment.transaction_reference or '-'}",
        f"Paid on     {payment.paid_on.isoformat() if payment.paid_on else '-'}",
        f"Payer       {payment.payer_name or '-'} ({payment.payer_bank or '-'})",
        f"Submitted   {payment.created_at:%Y-%m-%d %H:%M} UTC",
    ]


def _load_payment(db: Session, raw_id: str):
    try:
        payment_id = uuid.UUID(raw_id)
    except ValueError:
        raise CliError("Payment id must be a UUID.") from None
    from app.models import Payment

    payment = db.get(Payment, payment_id)
    if payment is None:
        raise CliError("No payment with that id.")
    business = db.get(Business, payment.business_id)
    return payment, business.name


def _confirm(question: str, assume_yes: bool) -> None:
    if assume_yes:
        return
    if not sys.stdin.isatty():
        raise CliError("No terminal to confirm on; re-run with --yes after checking the bank statement.")
    if input(f"{question} [y/N] ").strip().lower() not in {"y", "yes"}:
        raise CliError("Cancelled; nothing changed.")


def payments_pending(args: argparse.Namespace) -> int:
    from app.services.payments.bank_transfer import list_pending

    with new_session() as db:
        rows = list_pending(db)
    if not rows:
        print("No bank transfers waiting for review.")
        return 0
    for payment, business_name in rows:
        print("\n".join(_payment_lines(payment, business_name)) + "\n")
    print(f"{len(rows)} waiting. Check each against the bank statement, then approve or reject it.")
    return 0


def payments_show(args: argparse.Namespace) -> int:
    try:
        with new_session() as db:
            payment, business_name = _load_payment(db, args.payment_id)
            lines = _payment_lines(payment, business_name)
            if payment.reviewed_at:
                lines.append(f"Reviewed    {payment.reviewed_at:%Y-%m-%d %H:%M} UTC by {payment.reviewed_by}")
            if payment.failure_reason:
                lines.append(f"Reason      {payment.failure_reason}")
            if payment.period_end:
                lines.append(f"Covers      {payment.period_start:%Y-%m-%d} to {payment.period_end:%Y-%m-%d}")
    except CliError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def payments_review(args: argparse.Namespace) -> int:
    from app.services.payments import bank_transfer
    from app.services.payments.entitlement import BillingError

    approving = args.action == "approve"
    try:
        admin = _required_text(args.admin, "--admin (your name, for the audit log)")
        with new_session() as db:
            payment, business_name = _load_payment(db, args.payment_id)
            print("\n".join(_payment_lines(payment, business_name)))
            if approving:
                item = bank_transfer.describe(payment)
                _confirm(f"Is this exact amount and reference on the bank statement? Approve and grant {item}?", args.yes)
                end = bank_transfer.approve(db, payment.id, admin, (args.note or "").strip() or None)
                print(f"Approved. {business_name}: {item}" + (f", paid until {end:%Y-%m-%d}." if end else " added."))
            else:
                _confirm("Reject this transfer? The owner will see the reason.", args.yes)
                bank_transfer.reject(db, payment.id, admin, args.reason)
                print("Rejected. The plan is unchanged and the owner has been notified.")
    except (CliError, BillingError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def billing_daily(args: argparse.Namespace) -> int:
    from app.services.payments.daily import run_daily

    with new_session() as db:
        result = run_daily(db)
    print(f"Renewal reminders: {result.reminders}. Plans ended: {result.expired}. Abandoned checkouts closed: {result.abandoned_checkouts}.")
    return 0


# --- AI minutes -------------------------------------------------------------------------


def _business_id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise CliError("Business id must be a UUID.") from None


def _balance_lines(b) -> list[str]:
    from app.services.payments.plans import PLAN_NAMES

    lines = [f"Plan        {PLAN_NAMES[b.plan]}"]
    if b.period_start:
        lines.append(f"Period      {b.period_start:%Y-%m-%d} to {b.period_end:%Y-%m-%d}")
        lines.append(f"Plan mins   {b.plan_used // 60} used of {b.plan_included // 60}")
    lines.append(f"Extra mins  {b.extra_left // 60} left")
    lines.append(f"Remaining   {b.remaining // 60} minutes")
    return lines


def minutes_show(args: argparse.Namespace) -> int:
    from app.services import minutes

    try:
        business_id = _business_id(args.business_id)
        with new_session() as db:
            if db.get(Business, business_id) is None:
                raise CliError("No business with that id.")
            print("\n".join(_balance_lines(minutes.balance(db, business_id))))
    except CliError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def minutes_grant(args: argparse.Namespace) -> int:
    from app.services import minutes

    try:
        admin = _required_text(args.admin, "--admin (your name, for the audit log)")
        business_id = _business_id(args.business_id)
        with new_session() as db:
            b = minutes.adjust(db, business_id, args.minutes, args.reason, admin)
        print(f"Done. {'Added' if args.minutes > 0 else 'Removed'} {abs(args.minutes)} extra minutes.")
        print("\n".join(_balance_lines(b)))
    except (CliError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def usage_report(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from app.core.config import get_settings
    from app.services import minutes
    from app.services.payments.entitlement import add_months

    try:
        now = datetime.now(UTC)
        year, month = (int(x) for x in args.month.split("-")) if args.month else (now.year, now.month)
        start = datetime(year, month, 1, tzinfo=UTC)
    except ValueError:
        print("--month must look like 2026-12.", file=sys.stderr)
        return 1
    end = add_months(start)
    cost_per_minute = get_settings().cost_per_minute_paisa / 100
    with new_session() as db:
        rows = minutes.usage_report(db, start, end)
    print(f"AI minutes and income, {start:%B %Y} (UTC). Cost estimate: Rs {cost_per_minute:,.2f} a minute (COST_PER_MINUTE_PAISA).\n")
    print(f"{'Business':30} {'Plan':13} {'Calls':>5} {'Minutes':>8} {'Unbilled':>8} {'Income Rs':>10} {'Cost Rs':>9}")
    calls = minutes_total = unbilled = income = cost_total = 0
    for r in rows:
        cost = r.minutes * cost_per_minute
        print(f"{r.business[:30]:30} {r.plan:13} {r.calls:>5} {r.minutes:>8.1f} {r.unbilled_minutes:>8.1f} {r.revenue_paisa / 100:>10,.0f} {cost:>9,.0f}")
        calls, minutes_total, unbilled = calls + r.calls, minutes_total + r.minutes, unbilled + r.unbilled_minutes
        income, cost_total = income + r.revenue_paisa, cost_total + cost
    print(f"{'Total':30} {'':13} {calls:>5} {minutes_total:>8.1f} {unbilled:>8.1f} {income / 100:>10,.0f} {cost_total:>9,.0f}")
    print(f"\nIncome minus estimated AI cost: Rs {income / 100 - cost_total:,.0f}. Compare the cost with your provider bills.")
    return 0


def main(argv: list[str] | None = None) -> int:
    # allow_abbrev=False: otherwise "--password x" would match --password-stdin and argparse
    # would print the password in its "unrecognized arguments" error.
    parser = argparse.ArgumentParser(prog="python -m app.cli", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)

    owner = commands.add_parser("create-owner", help="create a business and its owner account", allow_abbrev=False)
    owner.add_argument("--password", help=argparse.SUPPRESS)
    owner.add_argument("--business", required=True, help="business name")
    owner.add_argument("--name", required=True, help="owner's full name")
    owner.add_argument("--email", required=True)
    owner.add_argument("--phone")
    owner.add_argument("--password-stdin", action="store_true", help="read the password from stdin instead of prompting")
    owner.add_argument("--time-zone", default="Asia/Karachi")
    owner.add_argument("--currency", default="PKR")
    owner.set_defaults(func=create_owner)

    member = commands.add_parser(
        "add-member", help="emergency only: give a person a login directly (owners normally invite by email from Settings)", allow_abbrev=False
    )
    member.add_argument("--password", help=argparse.SUPPRESS)
    member.add_argument("--business-id", required=True)
    member.add_argument("--role", required=True, choices=[r.value for r in UserRole])
    member.add_argument("--email", required=True)
    member.add_argument("--name", help="required when the email has no account yet")
    member.add_argument("--phone")
    member.add_argument("--staff-id", help="the staff row this login belongs to (STAFF only)")
    member.add_argument("--password-stdin", action="store_true", help="read the password from stdin instead of prompting")
    member.set_defaults(func=add_member)

    payments = commands.add_parser("payments", help="review bank transfers", allow_abbrev=False)
    payment_cmds = payments.add_subparsers(dest="payments_command", required=True)
    payment_cmds.add_parser("pending", help="list bank transfers waiting for review").set_defaults(func=payments_pending)
    show = payment_cmds.add_parser("show", help="show one payment")
    show.add_argument("payment_id")
    show.set_defaults(func=payments_show)
    approve = payment_cmds.add_parser("approve", help="approve a bank transfer after checking the bank statement", allow_abbrev=False)
    approve.add_argument("payment_id")
    approve.add_argument("--admin", required=True, help="your name, recorded in the audit log")
    approve.add_argument("--note", help="internal note (not shown to the owner)")
    approve.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    approve.set_defaults(func=payments_review, action="approve")
    reject = payment_cmds.add_parser("reject", help="reject a bank transfer that isn't on the bank statement", allow_abbrev=False)
    reject.add_argument("payment_id")
    reject.add_argument("--admin", required=True, help="your name, recorded in the audit log")
    reject.add_argument("--reason", required=True, help="shown to the owner")
    reject.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    reject.set_defaults(func=payments_review, action="reject")

    billing = commands.add_parser("billing", help="scheduled billing work", allow_abbrev=False)
    billing_cmds = billing.add_subparsers(dest="billing_command", required=True)
    billing_cmds.add_parser("daily", help="renewal reminders, expiry, abandoned checkouts (run daily)").set_defaults(func=billing_daily)

    mins = commands.add_parser("minutes", help="a business's AI receptionist minutes", allow_abbrev=False)
    mins_cmds = mins.add_subparsers(dest="minutes_command", required=True)
    mshow = mins_cmds.add_parser("show", help="plan and extra minutes left")
    mshow.add_argument("business_id")
    mshow.set_defaults(func=minutes_show)
    grant = mins_cmds.add_parser("grant", help="give extra minutes (negative takes them back)", allow_abbrev=False)
    grant.add_argument("business_id")
    grant.add_argument("minutes", type=int)
    grant.add_argument("--admin", required=True, help="your name, recorded in the audit log")
    grant.add_argument("--reason", required=True, help="recorded in the audit log")
    grant.set_defaults(func=minutes_grant)

    usage = commands.add_parser("usage", help="usage and income reports", allow_abbrev=False)
    usage_cmds = usage.add_subparsers(dest="usage_command", required=True)
    report = usage_cmds.add_parser("report", help="AI minutes, income and estimated cost per business for a month")
    report.add_argument("--month", help="YYYY-MM (default: this month)")
    report.set_defaults(func=usage_report)

    args = parser.parse_args(argv)
    if getattr(args, "password", None) is not None:
        # The old flag is parsed only so its value is swallowed instead of echoed in a usage error.
        print("--password is not accepted (it leaks into shell history). Omit it to be prompted, or use --password-stdin.", file=sys.stderr)
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
