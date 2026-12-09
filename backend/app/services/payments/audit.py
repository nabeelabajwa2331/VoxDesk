"""Append-only billing audit trail. Never put secrets, keys or card data in `details`."""

import uuid

from sqlalchemy.orm import Session

from app.models import BillingAuditLog


def record(
    db: Session,
    business_id: uuid.UUID,
    action: str,
    *,
    actor: str,
    actor_user_id: uuid.UUID | None = None,
    actor_label: str | None = None,
    payment_id: uuid.UUID | None = None,
    details: dict | None = None,
) -> None:
    """Add an audit row to the current transaction. Caller commits."""
    db.add(
        BillingAuditLog(
            business_id=business_id,
            payment_id=payment_id,
            actor=actor,
            actor_user_id=actor_user_id,
            actor_label=actor_label,
            action=action,
            details=details or {},
        )
    )
