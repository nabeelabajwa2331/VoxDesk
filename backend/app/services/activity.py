"""Append entries to the business activity feed (read in step 4c)."""

import uuid

from sqlalchemy.orm import Session

from app.db.enums import ActivityActor, ActivityKind, UserRole
from app.models import ActivityEvent
from app.services.auth import AuthContext

_ACTOR = {UserRole.OWNER: ActivityActor.OWNER, UserRole.RECEPTIONIST: ActivityActor.RECEPTION, UserRole.STAFF: ActivityActor.STAFF}


def log_activity(
    db: Session,
    ctx: AuthContext,
    kind: ActivityKind,
    summary: str,
    appointment_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
) -> None:
    """Adds to the session; the caller's commit saves it with the change it describes."""
    db.add(
        ActivityEvent(
            business_id=ctx.business_id,
            kind=kind,
            actor=ctx.actor or _ACTOR[ctx.role],
            actor_user_id=ctx.user.id,
            summary=summary,
            appointment_id=appointment_id,
            customer_id=customer_id,
        )
    )


def first_name(name: str) -> str:
    return name.split()[0] if name.split() else name
