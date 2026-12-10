"""New salons: public owner sign-up with email confirmation, and the shared code that
creates a business with its first owner (also used by `python -m app.cli create-owner`).

Sign-up never reveals whether an email is registered: it always answers "check your
email". A new address gets a confirmation link; a registered one gets a "you already have
an account" email instead. The owner can't sign in until the link is used.
"""

import re
from datetime import time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import emails
from app.api.errors import ApiError
from app.core.config import get_settings
from app.core.mailer import Mail
from app.core.security import MIN_PASSWORD_LENGTH, hash_password, hash_token, new_session_token
from app.db.enums import UserRole
from app.models import Business, BusinessHours, BusinessMembership, EmailToken, User, UserSession
from app.services.auth import AuthContext, _usable_membership, open_session
from app.services.business import default_receptionist_config
from app.services.common import now_utc
from app.services.minutes import grant_trial

MAX_PASSWORD_LENGTH = 1024  # same as LoginIn, so every password created can sign in
EMAIL = re.compile(r"^\S+@\S+\.\S+$")  # same rule as app/schemas/common.py
VERIFY_TTL = timedelta(hours=24)
BAD_LINK = "This link is invalid or has expired."


class OnboardingError(ValueError):
    """Invalid input, phrased for the person who typed it."""

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.field = field


def normalize_email(raw: str) -> str:
    email = raw.strip().lower()
    if len(email) > 320 or not EMAIL.match(email):
        raise OnboardingError("Enter a valid email address.", "email")
    return email


def check_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise OnboardingError(f"Use at least {MIN_PASSWORD_LENGTH} characters.", "password")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise OnboardingError(f"Use at most {MAX_PASSWORD_LENGTH} characters.", "password")
    return password


def find_user(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(User.email == email)).first()  # citext: case-insensitive


def create_business_with_owner(
    db: Session,
    *,
    business_name: str,
    owner_name: str,
    email: str,
    password: str,
    phone: str | None = None,
    time_zone: str = "Asia/Karachi",
    currency: str = "PKR",
    verified: bool,
) -> tuple[Business, User, BusinessMembership]:
    """Business + default hours + receptionist settings + owner user + OWNER membership, in
    the caller's transaction (flushed, not committed). Raises IntegrityError on a duplicate
    email (users.email is unique), which the caller turns into its own message."""
    try:
        ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise OnboardingError(f"Unknown time zone: {time_zone}", "timeZone") from None
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise OnboardingError("Currency must be a 3-letter ISO code, such as PKR or USD.", "currency")

    business = Business(name=business_name, time_zone=time_zone, currency=currency)
    # Mon-Sat 10:00-20:00 to start; the owner can change it in Settings.
    business.hours = [BusinessHours(weekday=d, opens_at=time(10), closes_at=time(20)) for d in range(1, 7)]
    db.add(business)
    db.flush()

    user = User(
        email=email, name=owner_name, phone=phone or None, password_hash=hash_password(password),
        email_verified_at=now_utc() if verified else None,
    )
    db.add_all([user, default_receptionist_config(business)])
    db.flush()  # users.email unique constraint fires here
    membership = BusinessMembership(business_id=business.id, user_id=user.id, role=UserRole.OWNER)
    db.add(membership)
    grant_trial(db, business.id)  # one-time free AI minutes
    db.flush()
    return business, user, membership


def _verify_link(db: Session, user: User) -> str:
    """Retire this user's unused confirmation links and issue a new one (caller commits)."""
    now = now_utc()
    db.execute(
        update(EmailToken)
        .where(EmailToken.user_id == user.id, EmailToken.purpose == "VERIFY_EMAIL", EmailToken.used_at.is_(None))
        .values(used_at=now)
    )
    token = new_session_token()
    db.add(EmailToken(user_id=user.id, purpose="VERIFY_EMAIL", token_hash=hash_token(token), expires_at=now + VERIFY_TTL))
    return f"{get_settings().app_base_url}/verify-email/{token}"


def _owner_business_name(db: Session, user: User) -> str:
    name = db.scalar(
        select(Business.name).join(BusinessMembership, BusinessMembership.business_id == Business.id)
        .where(BusinessMembership.user_id == user.id).order_by(BusinessMembership.created_at).limit(1)
    )
    return name or "your salon"


def signup(db: Session, *, business_name: str, owner_name: str, email: str, password: str, phone: str | None) -> Mail:
    """Create the salon and an unconfirmed owner, or (for a known email) prepare the right
    email instead. Returns the email to send after the response. Commits."""
    email = normalize_email(email)
    check_password(password)
    existing = find_user(db, email)
    if existing is not None:
        hash_password(password)  # same work as a real sign-up, so timing doesn't tell
        return _for_existing(db, existing)
    try:
        business, user, _ = create_business_with_owner(
            db, business_name=business_name, owner_name=owner_name, email=email, password=password, phone=phone, verified=False
        )
    except IntegrityError:  # the same email signed up a moment ago
        db.rollback()
        existing = find_user(db, email)
        return _for_existing(db, existing) if existing else _already_registered(email)
    link = _verify_link(db, user)
    db.commit()
    return emails.verify_email(email, owner_name, business.name, link)


def _for_existing(db: Session, user: User) -> Mail:
    if user.email_verified_at is None:  # signed up before but never confirmed: send a fresh link
        link = _verify_link(db, user)
        db.commit()
        return emails.verify_email(user.email, user.name, _owner_business_name(db, user), link)
    return _already_registered(user.email)


def _already_registered(email: str) -> Mail:
    base = get_settings().app_base_url
    return emails.already_registered(email, f"{base}/login", f"{base}/forgot-password")


def resend_verification(db: Session, email: str) -> Mail | None:
    """A fresh confirmation link for an unconfirmed account; nothing otherwise. Commits."""
    try:
        email = normalize_email(email)
    except OnboardingError:
        return None
    user = find_user(db, email)
    if user is None or user.email_verified_at is not None or not user.is_active:
        return None
    link = _verify_link(db, user)
    db.commit()
    return emails.verify_email(user.email, user.name, _owner_business_name(db, user), link)


def verify_email(db: Session, token: str, ip: str | None, user_agent: str | None) -> tuple[AuthContext, str]:
    """Use a confirmation link: mark the email confirmed and sign the owner in."""
    now = now_utc()
    row = db.scalars(
        select(EmailToken).where(EmailToken.token_hash == hash_token(token), EmailToken.purpose == "VERIFY_EMAIL").with_for_update()
    ).first()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise ApiError(400, "INVALID_LINK", BAD_LINK)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise ApiError(400, "INVALID_LINK", BAD_LINK)
    row.used_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now
    membership = _usable_membership(db, user)
    if membership is None:
        db.commit()
        raise ApiError(403, "FORBIDDEN", "Your account is not linked to an active business.")
    return open_session(db, user, membership, ip, user_agent)


# --- Forgot password -------------------------------------------------------------------

RESET_TTL = timedelta(hours=1)


def _retire_tokens(db: Session, user_id, purpose: str) -> None:
    db.execute(
        update(EmailToken)
        .where(EmailToken.user_id == user_id, EmailToken.purpose == purpose, EmailToken.used_at.is_(None))
        .values(used_at=now_utc())
    )


def request_reset(db: Session, email: str) -> Mail | None:
    """A reset link for an active account; nothing otherwise (the caller answers the same
    either way, so this can't reveal who has an account). Commits."""
    try:
        email = normalize_email(email)
    except OnboardingError:
        return None
    user = find_user(db, email)
    if user is None or not user.is_active:
        return None
    _retire_tokens(db, user.id, "RESET_PASSWORD")
    token = new_session_token()
    db.add(EmailToken(user_id=user.id, purpose="RESET_PASSWORD", token_hash=hash_token(token), expires_at=now_utc() + RESET_TTL))
    db.commit()
    return emails.reset_password(user.email, user.name, f"{get_settings().app_base_url}/reset-password/{token}")


def reset_password(db: Session, token: str, password: str, ip: str | None, user_agent: str | None) -> tuple[AuthContext, str]:
    """Set the new password, sign the user out everywhere, then sign them in here."""
    check_password(password)
    now = now_utc()
    row = db.scalars(
        select(EmailToken).where(EmailToken.token_hash == hash_token(token), EmailToken.purpose == "RESET_PASSWORD").with_for_update()
    ).first()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise ApiError(400, "INVALID_LINK", BAD_LINK)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise ApiError(400, "INVALID_LINK", BAD_LINK)

    user.password_hash = hash_password(password)
    if user.email_verified_at is None:
        user.email_verified_at = now  # the link reached their inbox
    _retire_tokens(db, user.id, "RESET_PASSWORD")  # includes this one
    memberships = select(BusinessMembership.id).where(BusinessMembership.user_id == user.id)
    db.execute(update(UserSession).where(UserSession.membership_id.in_(memberships), UserSession.revoked_at.is_(None)).values(revoked_at=now))

    membership = _usable_membership(db, user)
    if membership is None:
        db.commit()
        raise ApiError(403, "FORBIDDEN", "Your password was changed, but your account isn't linked to an active business.")
    return open_session(db, user, membership, ip, user_agent)
