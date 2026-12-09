"""Sign-in, cookie sessions and password changes.

A session belongs to one business membership, so every request knows exactly which
business (tenant) and role it acts as. The browser holds a random token; the database
only stores its SHA-256.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.errors import ApiError, unauthenticated, validation
from app.core.config import get_settings
from app.core.security import (
    MIN_PASSWORD_LENGTH,
    burn_password_check,
    hash_password,
    hash_token,
    needs_rehash,
    new_session_token,
    verify_password,
)
from app.db.enums import ActivityActor, BookingSource, UserRole
from app.models import Business, BusinessMembership, Staff, User, UserSession

# Write last_seen_at at most this often, not on every request.
TOUCH_INTERVAL = timedelta(minutes=5)
BAD_LOGIN = "Email or password is incorrect."


@dataclass
class AuthContext:
    """Who is calling and for which business. Every tenant query filters on business_id."""

    user: User
    membership: BusinessMembership
    business: Business
    session: UserSession | None
    # Set only for non-human callers (the AI receptionist): how bookings are sourced and
    # who the activity feed names. People signed in through a session leave these unset.
    source: BookingSource | None = None
    actor: ActivityActor | None = None

    @property
    def business_id(self) -> uuid.UUID:
        return self.business.id

    @property
    def role(self) -> UserRole:
        return self.membership.role

    @property
    def staff_id(self) -> uuid.UUID | None:
        return self.membership.staff_id


def _now() -> datetime:
    return datetime.now(UTC)


def _usable_membership(db: Session, user: User) -> BusinessMembership | None:
    """The user's first active membership. Staff memberships need an active staff row.

    The frontend has no business switcher yet, so a user in several businesses signs
    in to the one they joined first.
    """
    stmt = (
        select(BusinessMembership)
        .outerjoin(Staff, Staff.id == BusinessMembership.staff_id)
        .where(
            BusinessMembership.user_id == user.id,
            BusinessMembership.is_active.is_(True),
            (BusinessMembership.staff_id.is_(None)) | (Staff.is_active.is_(True)),
        )
        .order_by(BusinessMembership.created_at)
        .limit(1)
    )
    return db.scalars(stmt).first()


def login(db: Session, email: str, password: str, ip: str | None, user_agent: str | None) -> tuple[AuthContext, str]:
    """Check the password and open a session. Returns the context and the raw cookie token."""
    user = db.scalars(select(User).where(User.email == email.strip())).first()  # citext: case-insensitive
    if user is None or not user.is_active:
        burn_password_check(password)
        raise unauthenticated(BAD_LOGIN)
    if not verify_password(user.password_hash, password):
        raise unauthenticated(BAD_LOGIN)
    # Only after the password matched, so this can't be used to probe which emails exist.
    if user.email_verified_at is None:
        raise ApiError(403, "EMAIL_NOT_VERIFIED", "Confirm your email first. We sent you a link when you signed up.")

    membership = _usable_membership(db, user)
    if membership is None:
        raise ApiError(403, "FORBIDDEN", "Your account is not linked to an active business.")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return open_session(db, user, membership, ip, user_agent)


def open_session(
    db: Session, user: User, membership: BusinessMembership, ip: str | None, user_agent: str | None
) -> tuple[AuthContext, str]:
    """Start a cookie session for this membership and commit. Returns the context and the raw token."""
    now = _now()
    user.last_login_at = now
    token = new_session_token()
    session = UserSession(
        membership_id=membership.id,
        token_hash=hash_token(token),
        expires_at=now + timedelta(days=get_settings().session_ttl_days),
        last_seen_at=now,
        ip=ip,
        user_agent=(user_agent or "")[:500] or None,
    )
    db.add(session)
    db.commit()
    return AuthContext(user=user, membership=membership, business=membership.business, session=session), token


def revoke_membership_sessions(db: Session, membership_id: uuid.UUID) -> None:
    """End every live session of one membership (access removed). Caller commits."""
    db.execute(
        update(UserSession)
        .where(UserSession.membership_id == membership_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def resolve_session(db: Session, token: str) -> AuthContext | None:
    """Look up a live session by cookie token; None if unknown, expired, revoked or deactivated."""
    now = _now()
    row = db.execute(
        select(UserSession, BusinessMembership, User, Business)
        .join(BusinessMembership, BusinessMembership.id == UserSession.membership_id)
        .join(User, User.id == BusinessMembership.user_id)
        .join(Business, Business.id == BusinessMembership.business_id)
        .outerjoin(Staff, Staff.id == BusinessMembership.staff_id)
        .where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            BusinessMembership.is_active.is_(True),
            User.is_active.is_(True),
            (BusinessMembership.staff_id.is_(None)) | (Staff.is_active.is_(True)),
        )
    ).first()
    if row is None:
        return None
    session, membership, user, business = row
    if session.last_seen_at is None or now - session.last_seen_at > TOUCH_INTERVAL:
        session.last_seen_at = now
        db.commit()
    return AuthContext(user=user, membership=membership, business=business, session=session)


def logout(db: Session, token: str) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.token_hash == hash_token(token), UserSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    db.commit()


def change_password(db: Session, ctx: AuthContext, current: str, new: str) -> None:
    """Verify the current password, set the new one, and sign out the user's other sessions."""
    if not verify_password(ctx.user.password_hash, current):
        raise validation("Your current password is not correct.", {"current": "Not correct."})
    if len(new) < MIN_PASSWORD_LENGTH:
        message = f"Use at least {MIN_PASSWORD_LENGTH} characters."
        raise validation(message, {"next": message})

    ctx.user.password_hash = hash_password(new)
    member_ids = select(BusinessMembership.id).where(BusinessMembership.user_id == ctx.user.id)
    db.execute(
        update(UserSession)
        .where(
            UserSession.membership_id.in_(member_ids),
            UserSession.id != ctx.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=_now())
    )
    db.commit()
