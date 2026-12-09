"""In-app notifications to a business's owners about billing.
(Email / WhatsApp / SMS delivery doesn't exist yet; see feed.notify_staff_member.)"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import UserRole
from app.models import BusinessMembership, Notification

BILLING_HREF = "/owner/settings#billing"


def notify_owners(db: Session, business_id: uuid.UUID, title: str, body: str, href: str | None = BILLING_HREF) -> None:
    """One notification per active owner membership. Caller commits."""
    owners = db.scalars(
        select(BusinessMembership.id).where(
            BusinessMembership.business_id == business_id,
            BusinessMembership.role == UserRole.OWNER,
            BusinessMembership.is_active.is_(True),
        )
    )
    for membership_id in owners:
        db.add(Notification(membership_id=membership_id, title=title, body=body, href=href))
