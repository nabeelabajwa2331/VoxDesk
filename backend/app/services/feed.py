"""Activity feed (business-wide) and in-app notifications (per membership)."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import ActivityEvent, BusinessMembership, Notification, User
from app.schemas.workspace import ActivityOut, NotificationOut
from app.services.auth import AuthContext
from app.services.common import now_utc

MAX_ITEMS = 200
NOTIFICATIONS_SHOWN = 50


def list_activity(db: Session, ctx: AuthContext, limit: int) -> list[ActivityOut]:
    rows = db.execute(
        select(ActivityEvent, User.name)
        .outerjoin(User, User.id == ActivityEvent.actor_user_id)
        .where(ActivityEvent.business_id == ctx.business_id)
        .order_by(ActivityEvent.created_at.desc(), ActivityEvent.id)
        .limit(min(limit, MAX_ITEMS))
    ).all()
    return [
        ActivityOut(id=e.id, kind=e.kind, actor=e.actor, actor_name=name, text=e.summary, created_at=e.created_at) for e, name in rows
    ]


def list_notifications(db: Session, ctx: AuthContext) -> list[NotificationOut]:
    rows = db.scalars(
        select(Notification)
        .where(Notification.membership_id == ctx.membership.id)
        .order_by(Notification.created_at.desc())
        .limit(NOTIFICATIONS_SHOWN)
    ).all()
    return [
        NotificationOut(id=n.id, title=n.title, body=n.body, created_at=n.created_at, read=n.read_at is not None, href=n.href)
        for n in rows
    ]


def mark_all_read(db: Session, ctx: AuthContext) -> None:
    db.execute(
        update(Notification)
        .where(Notification.membership_id == ctx.membership.id, Notification.read_at.is_(None))
        .values(read_at=now_utc())
    )
    db.commit()


def notify_staff_member(db: Session, business_id: uuid.UUID, staff_id: uuid.UUID, title: str, body: str, href: str | None) -> None:
    """In-app notification for the staff member's login, if they have one. Caller commits.
    (Email / WhatsApp / SMS delivery is step 8.)"""
    membership_id = db.scalars(
        select(BusinessMembership.id).where(
            BusinessMembership.business_id == business_id,
            BusinessMembership.staff_id == staff_id,
            BusinessMembership.is_active.is_(True),
        )
    ).first()
    if membership_id:
        db.add(Notification(membership_id=membership_id, title=title, body=body, href=href))
