"""The owner's team: members, email invitations for receptionists and staff, and removing
or restoring someone's access. Everything is scoped to the owner's own business.

An invitation is a single link (only its SHA-256 is stored) that lets the invited person
set their own password, or confirm with the password of the VoxDesk account they already
have. Accepting creates the membership and signs them in. Nobody else ever handles
their password.
"""

import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import emails
from app.api.errors import ApiError, not_found, validation
from app.core.config import get_settings
from app.core.mailer import Mail
from app.core.security import hash_password, hash_token, new_session_token, verify_password
from app.db.enums import UserRole
from app.models import Business, BusinessMembership, Staff, StaffInvitation, User
from app.schemas.team import AcceptInviteIn, InvitationOut, InvitationPreviewOut, InviteIn, TeamMemberOut, TeamOut
from app.services.auth import AuthContext, open_session, revoke_membership_sessions
from app.services.common import get_owned, now_utc
from app.services.onboarding import OnboardingError, check_password, find_user, normalize_email

INVITE_TTL = timedelta(days=7)
BAD_INVITE = "This invitation link is invalid, has expired or was already used."


def _live(q):
    return q.where(StaffInvitation.accepted_at.is_(None), StaffInvitation.revoked_at.is_(None))


# --- Owner side -----------------------------------------------------------------------


def invitation_out(inv: StaffInvitation) -> InvitationOut:
    return InvitationOut(
        id=inv.id, email=inv.email, name=inv.name, role=inv.role, staff_id=inv.staff_id, expires_at=inv.expires_at,
        expired=inv.expires_at <= now_utc(), sent_at=inv.last_sent_at or inv.created_at, created_at=inv.created_at,
    )


def list_team(db: Session, ctx: AuthContext) -> TeamOut:
    rows = db.execute(
        select(BusinessMembership, User)
        .join(User, User.id == BusinessMembership.user_id)
        .where(BusinessMembership.business_id == ctx.business_id)
        .order_by(BusinessMembership.is_active.desc(), BusinessMembership.role, User.name)
    )
    members = [
        TeamMemberOut(
            id=m.id, user_id=u.id, name=u.name, email=u.email, role=m.role, staff_id=m.staff_id,
            active=m.is_active, last_login_at=u.last_login_at, is_you=m.id == ctx.membership.id,
        )
        for m, u in rows
    ]
    invitations = db.scalars(
        _live(select(StaffInvitation).where(StaffInvitation.business_id == ctx.business_id)).order_by(StaffInvitation.created_at.desc())
    )
    return TeamOut(members=members, invitations=[invitation_out(i) for i in invitations])


def _link(token: str) -> str:
    return f"{get_settings().app_base_url}/invite/{token}"


def _email_for(db: Session, inv: StaffInvitation, inviter: str, token: str) -> Mail:
    business = db.get(Business, inv.business_id)
    return emails.invitation(inv.email, inv.name, business.name, inviter, inv.role.value, _link(token))


def invite(db: Session, ctx: AuthContext, body: InviteIn) -> tuple[InvitationOut, Mail]:
    try:
        email = normalize_email(body.email)
    except OnboardingError as exc:
        raise validation("Please fix the highlighted fields.", {"email": str(exc)}) from None

    name = body.name
    if body.role == UserRole.STAFF:
        if body.staff_id is None:
            raise validation("Choose which staff member this login is for.", {"staffId": "Required for staff."})
        staff = get_owned(db, Staff, body.staff_id, ctx.business_id, "Staff member")  # 404 for other salons
        if not staff.is_active:
            raise ApiError(409, "CONFLICT", "This staff member is inactive. Activate them first.")
        linked = select(BusinessMembership.id).where(BusinessMembership.staff_id == staff.id)
        if db.scalars(linked).first():
            raise ApiError(409, "CONFLICT", "This staff member already has a login.")
        name = name or staff.name
    elif body.staff_id is not None:
        raise validation("Receptionists aren't linked to a staff profile.", {"staffId": "Not used for receptionists."})

    member = db.execute(
        select(BusinessMembership.is_active)
        .join(User, User.id == BusinessMembership.user_id)
        .where(BusinessMembership.business_id == ctx.business_id, User.email == email)
    ).first()
    if member is not None:
        message = "This person is already on your team." if member.is_active else "This person was removed from your team. Restore their access instead."
        raise ApiError(409, "CONFLICT", message)

    now = now_utc()
    # A new invitation replaces any open one for the same person or staff profile.
    replaced = _live(update(StaffInvitation).where(StaffInvitation.business_id == ctx.business_id))
    conditions = [StaffInvitation.email == email]
    if body.staff_id:
        conditions.append(StaffInvitation.staff_id == body.staff_id)
    db.execute(replaced.where(or_(*conditions)).values(revoked_at=now))

    token = new_session_token()
    inv = StaffInvitation(
        business_id=ctx.business_id, role=body.role, staff_id=body.staff_id if body.role == UserRole.STAFF else None,
        email=email, name=name, token_hash=hash_token(token), invited_by_user_id=ctx.user.id,
        expires_at=now + INVITE_TTL, last_sent_at=now,
    )
    db.add(inv)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "CONFLICT", "An invitation for this person was just sent. Refresh and try again.") from None
    return invitation_out(inv), _email_for(db, inv, ctx.user.name, token)


def _owned_live_invitation(db: Session, ctx: AuthContext, invitation_id: uuid.UUID) -> StaffInvitation:
    inv = db.scalars(
        _live(select(StaffInvitation).where(StaffInvitation.id == invitation_id, StaffInvitation.business_id == ctx.business_id))
        .with_for_update()
    ).first()
    if inv is None:
        raise not_found("Invitation")
    return inv


def resend(db: Session, ctx: AuthContext, invitation_id: uuid.UUID) -> tuple[InvitationOut, Mail]:
    """New link (the old one stops working) with a fresh 7 days."""
    inv = _owned_live_invitation(db, ctx, invitation_id)
    now = now_utc()
    token = new_session_token()
    inv.token_hash, inv.expires_at, inv.last_sent_at = hash_token(token), now + INVITE_TTL, now
    db.commit()
    return invitation_out(inv), _email_for(db, inv, ctx.user.name, token)


def revoke(db: Session, ctx: AuthContext, invitation_id: uuid.UUID) -> None:
    inv = _owned_live_invitation(db, ctx, invitation_id)
    inv.revoked_at = now_utc()
    db.commit()


def set_member_active(db: Session, ctx: AuthContext, membership_id: uuid.UUID, active: bool) -> None:
    member = db.scalars(
        select(BusinessMembership)
        .where(BusinessMembership.id == membership_id, BusinessMembership.business_id == ctx.business_id)
        .with_for_update()
    ).first()
    if member is None:
        raise not_found("Team member")
    if member.id == ctx.membership.id:
        raise ApiError(409, "CONFLICT", "You can't change your own access.")
    if not active and member.role == UserRole.OWNER:
        owners = db.scalar(
            select(func.count()).select_from(BusinessMembership).where(
                BusinessMembership.business_id == ctx.business_id,
                BusinessMembership.role == UserRole.OWNER,
                BusinessMembership.is_active.is_(True),
            )
        )
        if owners <= 1:
            raise ApiError(409, "CONFLICT", "A salon needs at least one owner.")
    member.is_active = active
    if not active:
        revoke_membership_sessions(db, member.id)  # signed out everywhere, right now
    db.commit()


# --- Invited person (public, by token) --------------------------------------------------


def _by_token(db: Session, token: str, lock: bool = False) -> StaffInvitation:
    q = _live(select(StaffInvitation).where(StaffInvitation.token_hash == hash_token(token)))
    inv = db.scalars(q.with_for_update() if lock else q).first()
    if inv is None or inv.expires_at <= now_utc():
        raise ApiError(404, "INVALID_LINK", BAD_INVITE)
    return inv


def preview(db: Session, token: str) -> InvitationPreviewOut:
    inv = _by_token(db, token)
    business = db.get(Business, inv.business_id)
    inviter = db.get(User, inv.invited_by_user_id) if inv.invited_by_user_id else None
    return InvitationPreviewOut(
        business_name=business.name, role=inv.role, email=inv.email, name=inv.name,
        invited_by=inviter.name if inviter else None, has_account=find_user(db, inv.email) is not None,
    )


def accept(db: Session, token: str, body: AcceptInviteIn, ip: str | None, user_agent: str | None) -> tuple[AuthContext, str]:
    """Create the membership (and the user, for a new person) and sign them in."""
    inv = _by_token(db, token, lock=True)
    now = now_utc()

    if inv.staff_id is not None:
        staff = db.get(Staff, inv.staff_id)
        if staff is None or not staff.is_active:
            raise ApiError(409, "CONFLICT", "This staff profile is no longer active. Ask the salon owner for a new invitation.")

    user = find_user(db, inv.email)
    if user is not None:
        # Existing VoxDesk account: they prove it's theirs with its password; it's not changed.
        if not user.is_active or not verify_password(user.password_hash, body.password):
            raise ApiError(401, "UNAUTHENTICATED", "That isn't the password for this account.")
        if user.email_verified_at is None:
            user.email_verified_at = now  # the invitation reached this inbox
    else:
        name = (body.name or inv.name or "").strip()
        if not name:
            raise validation("Please fix the highlighted fields.", {"name": "Enter your name."})
        try:
            check_password(body.password)
        except OnboardingError as exc:
            raise validation("Please fix the highlighted fields.", {"password": str(exc)}) from None
        user = User(email=inv.email, name=name[:120], password_hash=hash_password(body.password), email_verified_at=now)
        db.add(user)

    try:
        db.flush()  # a new user gets its id
        membership = BusinessMembership(business_id=inv.business_id, user_id=user.id, role=inv.role, staff_id=inv.staff_id)
        db.add(membership)
        inv.accepted_at = now
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "CONFLICT", "You're already part of this salon, or this login is already taken. Try signing in.") from None
    return open_session(db, user, membership, ip, user_agent)
