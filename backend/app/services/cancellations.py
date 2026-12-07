"""Cancellation requests (raised by customers via the AI receptionist or online) and their handling."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import ApiError, forbidden
from app.db.enums import ActivityKind, AppointmentStatus, CancellationStatus
from app.models import Appointment, CancellationRequest, Customer, User
from app.schemas.booking import CancellationRequestOut
from app.services.activity import log_activity
from app.services.appointments_read import fetch_appointments, visible_appointments
from app.services.auth import AuthContext
from app.services.booking import STAFF_HREF, mark_cancelled
from app.services.common import get_owned, now_utc
from app.services.feed import notify_staff_member


def _out_many(db: Session, ctx: AuthContext, requests: list[CancellationRequest]) -> list[CancellationRequestOut]:
    if not requests:
        return []
    appts = {
        a.id: a
        for a in fetch_appointments(db, ctx, visible_appointments(ctx).where(Appointment.id.in_([r.appointment_id for r in requests])))
    }
    resolver_ids = {r.resolved_by_user_id for r in requests if r.resolved_by_user_id}
    names = dict(db.execute(select(User.id, User.name).where(User.id.in_(resolver_ids))).tuples().all()) if resolver_ids else {}
    return [
        CancellationRequestOut(
            id=r.id,
            appointment=appts[r.appointment_id],
            requested_at=r.requested_at,
            reason=r.reason,
            channel=r.channel,
            status=r.status,
            resolved_at=r.resolved_at,
            resolved_by=names.get(r.resolved_by_user_id),
        )
        for r in requests
        if r.appointment_id in appts
    ]


def list_requests(db: Session, ctx: AuthContext, status: CancellationStatus | None) -> list[CancellationRequestOut]:
    stmt = select(CancellationRequest).where(CancellationRequest.business_id == ctx.business_id)
    if status:
        stmt = stmt.where(CancellationRequest.status == status)
    rows = db.scalars(stmt.order_by(CancellationRequest.requested_at.desc())).all()
    return _out_many(db, ctx, list(rows))


def _open_request(db: Session, ctx: AuthContext, request_id: uuid.UUID) -> CancellationRequest:
    request = get_owned(db, CancellationRequest, request_id, ctx.business_id, "Request")
    if request.status != CancellationStatus.OPEN:
        raise ApiError(409, "CONFLICT", "This request has already been handled.")
    return request


def _resolve(ctx: AuthContext, request: CancellationRequest, status: CancellationStatus, note: str | None = None) -> None:
    request.status = status
    request.resolved_at = now_utc()
    request.resolved_by_user_id = ctx.user.id
    request.resolution_note = note


def approve(db: Session, ctx: AuthContext, request_id: uuid.UUID) -> CancellationRequestOut:
    request = _open_request(db, ctx, request_id)
    appt = db.get(Appointment, request.appointment_id)
    if appt.status in (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED):
        mark_cancelled(appt, request.reason)
    _resolve(ctx, request, CancellationStatus.APPROVED)
    customer = db.get(Customer, appt.customer_id)
    log_activity(db, ctx, ActivityKind.CANCELLED, f"Cancelled at the customer’s request: {customer.name}", appt.id, customer.id)
    notify_staff_member(db, ctx.business_id, appt.staff_id, "Appointment cancelled", f"{customer.name} cancelled their appointment.", STAFF_HREF)
    db.commit()
    return _out_many(db, ctx, [request])[0]


def retain(db: Session, ctx: AuthContext, request_id: uuid.UUID, note: str) -> CancellationRequestOut:
    """Keep the booking after talking the customer round (if the business policy allows it)."""
    if not ctx.business.cancel_allow_retain:
        raise forbidden("Your cancellation policy does not allow keeping a booking after a request.")
    request = _open_request(db, ctx, request_id)
    _resolve(ctx, request, CancellationStatus.RETAINED, note.strip() or None)
    db.commit()
    return _out_many(db, ctx, [request])[0]
