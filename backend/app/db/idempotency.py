"""Idempotent booking writes (Idempotency-Key header, see frontend/src/api/http.ts).

Flow for POST /appointments and POST /appointments/{id}/reschedule, in ONE transaction:

1. resource_id = uuid4() for a create, or the appointment's id for a reschedule.
   fp = request_fingerprint(operation, body, target_id)   # target_id: the {id} in the URL
2. result = claim(db, ..., resource_id=resource_id, request_hash=fp)  BEFORE the write.
   - Claimed     -> do the write (a create must use id=resource_id), then commit.
   - Replay      -> return the appointment at result.resource_id, do nothing else.
   - Mismatch    -> respond with idempotency_mismatch().
3. If the write fails, roll back. That also removes the key, so the user can retry.

The key must be claimed first. A repeat of the same request then waits on the key row and
replays. If the write went first, the repeat would hit the no-overlap constraint and report
SLOT_UNAVAILABLE for a booking that succeeded.
"""

import enum
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.db.errors import ApiErrorSpec
from app.models.appointments import IdempotencyKey

OP_APPOINTMENT_CREATE = "appointment.create"
OP_APPOINTMENT_RESCHEDULE = "appointment.reschedule"


class ClaimStatus(enum.Enum):
    CLAIMED = "claimed"
    REPLAY = "replay"
    MISMATCH = "mismatch"


@dataclass(frozen=True)
class Claim:
    status: ClaimStatus
    resource_id: uuid.UUID


def request_fingerprint(operation: str, body: dict[str, Any], target_id: uuid.UUID | str | None = None) -> str:
    """SHA-256 hex of the whole request as canonical JSON: key order and whitespace don't matter.

    `target_id` is the resource in the URL. Without it, the same key and body sent for two
    different appointments would look like one request.
    """
    request = {"operation": operation, "target": None if target_id is None else str(target_id), "body": body}
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def claim(
    db: Session | Connection,
    *,
    business_id: uuid.UUID,
    operation: str,
    key: str,
    resource_id: uuid.UUID,
    request_hash: str,
    user_id: uuid.UUID | None = None,
) -> Claim:
    """Reserve the key for this transaction, or report what it was already used for.

    If another transaction holds the same key, the INSERT waits for it: on its commit we
    replay, on its rollback we claim. Needs READ COMMITTED (PostgreSQL's default), so the
    SELECT can see the row the other transaction just committed.
    """
    keys = IdempotencyKey.__table__
    inserted = db.execute(
        insert(keys)
        .values(
            business_id=business_id,
            operation=operation,
            key=key,
            user_id=user_id,
            resource_id=resource_id,
            request_hash=request_hash,
        )
        .on_conflict_do_nothing(index_elements=[keys.c.business_id, keys.c.operation, keys.c.key])
        .returning(keys.c.resource_id)
    ).scalar_one_or_none()
    if inserted is not None:
        return Claim(ClaimStatus.CLAIMED, inserted)

    existing = db.execute(
        select(keys.c.resource_id, keys.c.request_hash).where(
            keys.c.business_id == business_id, keys.c.operation == operation, keys.c.key == key
        )
    ).one()
    status = ClaimStatus.REPLAY if existing.request_hash == request_hash else ClaimStatus.MISMATCH
    return Claim(status, existing.resource_id)


def idempotency_mismatch() -> ApiErrorSpec:
    return ApiErrorSpec(
        422,
        "VALIDATION",
        "This request was already sent with different details. Refresh and try again.",
    )
