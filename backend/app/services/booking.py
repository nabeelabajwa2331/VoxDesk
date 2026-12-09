"""Appointment reads and writes: list, get, book, reschedule, cancel, status.

Double booking is prevented twice: the slot must be offered by compute_slots, and the
database's EXCLUDE constraint rejects any overlap that slips through a race. Booking
writes are idempotent per (business, operation, Idempotency-Key).
"""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found, validation
from app.db.idempotency import idempotency_mismatch, request_fingerprint
from app.db.enums import ActivityKind, AppointmentStatus, BookingSource, CancellationStatus, UserRole
from app.models import Appointment, CancellationRequest, Customer, IdempotencyKey, Service, Staff, StaffService
from app.schemas.booking import AppointmentCreate, RescheduleIn, SlotOut
from app.schemas.catalog import AppointmentOut
from app.services.activity import first_name, log_activity
from app.services.appointments_read import fetch_appointments, visible_appointments
from app.services.auth import AuthContext
from app.services.availability import compute_slots, is_slot_free
from app.services.common import get_owned, now_utc
from app.services.feed import notify_staff_member

MAX_LIST = 1000
OVERLAP_CONSTRAINT = "ex_appointments_staff_no_overlap"
UPCOMING = (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED)

SLOT_TAKEN = "That time is no longer available. Pick another slot."


STAFF_HREF = "/staff/appointments"


def _local(ctx: AuthContext, moment: datetime) -> str:
    """e.g. 'Thu 10 Dec, 10:00' in the business time zone."""
    return moment.astimezone(ZoneInfo(ctx.business.time_zone)).strftime("%a %d %b, %H:%M")


def _slot_unavailable() -> ApiError:
    return ApiError(409, "SLOT_UNAVAILABLE", SLOT_TAKEN)


def _constraint(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


# ---- reads -------------------------------------------------------------------------------


def list_appointments(
    db: Session,
    ctx: AuthContext,
    *,
    from_: datetime | None,
    to: datetime | None,
    status: list[AppointmentStatus] | None,
    staff_id: uuid.UUID | None,
    service_id: uuid.UUID | None,
    customer_id: uuid.UUID | None,
    search: str | None,
    sort: str,
    limit: int | None,
) -> list[AppointmentOut]:
    a = Appointment
    stmt = visible_appointments(ctx)
    if from_:
        stmt = stmt.where(a.ends_at > from_)  # overlaps the window
    if to:
        stmt = stmt.where(a.starts_at < to)
    if status:
        stmt = stmt.where(a.status.in_(status))
    if staff_id:
        stmt = stmt.where(a.staff_id == staff_id)
    if service_id:
        stmt = stmt.where(a.service_id == service_id)
    if customer_id:
        stmt = stmt.where(a.customer_id == customer_id)
    term = (search or "").strip().lower()
    if term:
        compact = term.replace(" ", "")
        conditions = [
            func.lower(Customer.name).contains(term, autoescape=True),
            func.lower(Service.name).contains(term, autoescape=True),
        ]
        if ctx.role != UserRole.STAFF:
            conditions.append(func.regexp_replace(Customer.phone, r"\s", "", "g").contains(compact, autoescape=True))
        matching = (
            select(a.id)
            .join(Customer, Customer.id == a.customer_id)
            .join(Service, Service.id == a.service_id)
            .where(a.business_id == ctx.business_id, or_(*conditions))
        )
        stmt = stmt.where(a.id.in_(matching))
    order = a.starts_at.desc() if sort == "desc" else a.starts_at.asc()
    stmt = stmt.order_by(order, a.id).limit(min(limit or MAX_LIST, MAX_LIST))
    return fetch_appointments(db, ctx, stmt)


def get_appointment(db: Session, ctx: AuthContext, appointment_id: uuid.UUID) -> AppointmentOut:
    rows = fetch_appointments(db, ctx, visible_appointments(ctx).where(Appointment.id == appointment_id))
    if not rows:
        raise not_found("Appointment")
    return rows[0]


def availability(
    db: Session,
    ctx: AuthContext,
    service_id: uuid.UUID,
    day: date,
    staff_id: uuid.UUID | None,
    exclude_appointment_id: uuid.UUID | None,
) -> list[SlotOut]:
    service = get_owned(db, Service, service_id, ctx.business_id, "Service")
    duration = None
    if exclude_appointment_id:  # rescheduling keeps the appointment's own length
        appt = get_owned(db, Appointment, exclude_appointment_id, ctx.business_id, "Appointment")
        duration = appt.ends_at - appt.starts_at
    return compute_slots(db, ctx.business, service, day, staff_id, exclude_appointment_id, duration)


# ---- writes ------------------------------------------------------------------------------


def _fingerprint(operation: str, body, target_id: uuid.UUID | None = None) -> str:
    """Hash of the request, stored with its Idempotency-Key (see app/db/idempotency.py)."""
    return request_fingerprint(operation, body.model_dump(mode="json"), target_id)


def _replayed(db: Session, ctx: AuthContext, operation: str, key: str | None, fp: str) -> uuid.UUID | None:
    """The resource an earlier request with this key made. The same key with a different
    request is refused rather than answered with the first request's result."""
    if not key:
        return None
    row = db.get(IdempotencyKey, (ctx.business_id, operation, key))
    if row is None:
        return None
    if row.request_hash != fp:
        spec = idempotency_mismatch()
        raise ApiError(spec.status, spec.code, spec.message, spec.fields or None)
    return row.resource_id


def _remember(db: Session, ctx: AuthContext, operation: str, key: str | None, fp: str, resource_id: uuid.UUID) -> None:
    if key:
        db.add(
            IdempotencyKey(
                business_id=ctx.business_id, operation=operation, key=key, user_id=ctx.user.id, resource_id=resource_id, request_hash=fp
            )
        )


def _write_conflict(db: Session, ctx: AuthContext, operation: str, key: str | None, fp: str, exc: IntegrityError) -> uuid.UUID:
    """Translate an IntegrityError from a racing booking write. The violation can surface at
    any flush (explicit, autoflush or commit), so callers wrap the whole write.

    If a request with the same Idempotency-Key won, return its resource id (the loser may
    have hit either the key's primary key or the overlap constraint). A slot taken by a
    different request is a 409. Anything else is re-raised."""
    db.rollback()
    if replay := _replayed(db, ctx, operation, key, fp):
        return replay
    if _constraint(exc) == OVERLAP_CONSTRAINT:
        raise _slot_unavailable() from None
    raise exc


def _replay_or_slot_taken(db: Session, ctx: AuthContext, operation: str, key: str | None, fp: str) -> AppointmentOut:
    """The slot looks taken. It may be taken by an earlier request with this same key that
    committed after our first replay check (a client retry racing its original), so look again."""
    if replay := _replayed(db, ctx, operation, key, fp):
        return get_appointment(db, ctx, replay)
    raise _slot_unavailable()


def _bookable_staff(db: Session, ctx: AuthContext, staff_id: uuid.UUID, service: Service) -> Staff:
    staff = get_owned(db, Staff, staff_id, ctx.business_id, "Staff member")
    offers = db.get(StaffService, (staff.id, service.id))
    if not staff.is_active or offers is None:
        message = f"{staff.name} does not offer {service.name}."
        raise validation(message, {"staffId": message})
    return staff


def _source(ctx: AuthContext) -> BookingSource:
    if ctx.source is not None:  # e.g. AI_CALL for the AI receptionist
        return ctx.source
    return BookingSource.OWNER if ctx.role == UserRole.OWNER else BookingSource.RECEPTION


def create_appointment(
    db: Session,
    ctx: AuthContext,
    body: AppointmentCreate,
    key: str | None,
    status: AppointmentStatus = AppointmentStatus.CONFIRMED,
) -> AppointmentOut:
    """`status=PENDING` is for bookings that reception must confirm (AI receptionist with
    "require confirmation" on); people booking in the dashboard always confirm."""
    op = "appointment.create"
    fp = _fingerprint(op, body)
    if replay := _replayed(db, ctx, op, key, fp):
        return get_appointment(db, ctx, replay)

    customer = get_owned(db, Customer, body.customer_id, ctx.business_id, "Customer")
    service = get_owned(db, Service, body.service_id, ctx.business_id, "Service")
    if not service.is_active:
        raise validation(f"{service.name} is not offered right now.", {"serviceId": "This service is turned off."})
    staff = _bookable_staff(db, ctx, body.staff_id, service)
    if not is_slot_free(db, ctx.business, service, staff.id, body.start):
        return _replay_or_slot_taken(db, ctx, op, key, fp)

    appt = Appointment(
        business_id=ctx.business_id,
        customer_id=customer.id,
        staff_id=staff.id,
        service_id=service.id,
        starts_at=body.start,
        ends_at=body.start + timedelta(minutes=service.duration_min),
        status=status,
        source=_source(ctx),
        price=service.price,  # snapshot
        notes=body.notes,
        created_by_user_id=ctx.user.id,
    )
    try:
        db.add(appt)
        db.flush()
        _remember(db, ctx, op, key, fp, appt.id)
        log_activity(
            db, ctx, ActivityKind.BOOKED, f"Booked: {service.name} with {first_name(staff.name)} for {customer.name}", appt.id, customer.id
        )
        notify_staff_member(
            db, ctx.business_id, staff.id, "New booking", f"{service.name} for {customer.name}, {_local(ctx, appt.starts_at)}.", STAFF_HREF
        )
        db.commit()
    except IntegrityError as exc:
        return get_appointment(db, ctx, _write_conflict(db, ctx, op, key, fp, exc))
    return get_appointment(db, ctx, appt.id)


def reschedule_appointment(db: Session, ctx: AuthContext, appointment_id: uuid.UUID, body: RescheduleIn, key: str | None) -> AppointmentOut:
    op = "appointment.reschedule"
    fp = _fingerprint(op, body, appointment_id)
    appt = get_owned(db, Appointment, appointment_id, ctx.business_id, "Appointment")
    if replay := _replayed(db, ctx, op, key, fp):
        return get_appointment(db, ctx, replay)
    if appt.status not in UPCOMING:
        raise ApiError(409, "CONFLICT", "Only upcoming appointments can be moved.")

    service = db.get(Service, appt.service_id)
    staff = _bookable_staff(db, ctx, body.staff_id, service)
    duration = appt.ends_at - appt.starts_at
    if not is_slot_free(db, ctx.business, service, staff.id, body.start, exclude_appointment_id=appt.id, duration=duration):
        return _replay_or_slot_taken(db, ctx, op, key, fp)

    previous_staff_id = appt.staff_id
    try:
        appt.starts_at, appt.ends_at = body.start, body.start + duration
        appt.staff_id = staff.id
        appt.status = AppointmentStatus.CONFIRMED
        _remember(db, ctx, op, key, fp, appt.id)
        customer = db.get(Customer, appt.customer_id)
        log_activity(db, ctx, ActivityKind.RESCHEDULED, f"Moved: {customer.name} to a new time", appt.id, customer.id)
        when = _local(ctx, appt.starts_at)
        notify_staff_member(db, ctx.business_id, staff.id, "Appointment moved", f"{service.name} for {customer.name} is now {when}.", STAFF_HREF)
        if previous_staff_id != staff.id:
            notify_staff_member(
                db, ctx.business_id, previous_staff_id, "Appointment reassigned", f"{service.name} for {customer.name} moved to {staff.name}.", STAFF_HREF
            )
        db.commit()
    except IntegrityError as exc:
        return get_appointment(db, ctx, _write_conflict(db, ctx, op, key, fp, exc))
    return get_appointment(db, ctx, appt.id)


def resolve_open_requests(db: Session, ctx: AuthContext, appointment_id: uuid.UUID, status: CancellationStatus, note: str | None = None) -> None:
    for request in db.scalars(
        select(CancellationRequest).where(
            CancellationRequest.appointment_id == appointment_id, CancellationRequest.status == CancellationStatus.OPEN
        )
    ):
        request.status = status
        request.resolved_at = now_utc()
        request.resolved_by_user_id = ctx.user.id
        request.resolution_note = note


def mark_cancelled(appt: Appointment, reason: str | None) -> None:
    appt.status = AppointmentStatus.CANCELLED
    appt.cancelled_at = now_utc()
    appt.cancel_reason = reason or None


def cancel_appointment(db: Session, ctx: AuthContext, appointment_id: uuid.UUID, reason: str) -> AppointmentOut:
    appt = get_owned(db, Appointment, appointment_id, ctx.business_id, "Appointment")
    if appt.status not in UPCOMING:
        raise ApiError(409, "CONFLICT", "This appointment can no longer be cancelled.")
    mark_cancelled(appt, reason.strip())
    resolve_open_requests(db, ctx, appt.id, CancellationStatus.APPROVED)
    customer = db.get(Customer, appt.customer_id)
    log_activity(db, ctx, ActivityKind.CANCELLED, f"Cancelled: appointment for {customer.name}", appt.id, customer.id)
    notify_staff_member(
        db, ctx.business_id, appt.staff_id, "Appointment cancelled", f"{customer.name}, {_local(ctx, appt.starts_at)}.", STAFF_HREF
    )
    db.commit()
    return get_appointment(db, ctx, appt.id)


def set_status(db: Session, ctx: AuthContext, appointment_id: uuid.UUID, status: AppointmentStatus) -> AppointmentOut:
    appt = get_owned(db, Appointment, appointment_id, ctx.business_id, "Appointment")
    if status == AppointmentStatus.CONFIRMED:
        if appt.status != AppointmentStatus.PENDING:
            raise ApiError(409, "CONFLICT", "Only pending appointments can be confirmed.")
    else:  # COMPLETED / NO_SHOW
        if appt.status not in UPCOMING:
            raise ApiError(409, "CONFLICT", "This appointment can no longer be updated.")
        if appt.starts_at > now_utc():
            raise ApiError(409, "CONFLICT", "This appointment has not started yet.")
    appt.status = status
    if status == AppointmentStatus.CONFIRMED:
        customer = db.get(Customer, appt.customer_id)
        log_activity(db, ctx, ActivityKind.CONFIRMED, f"Confirmed: appointment for {customer.name}", appt.id, customer.id)
    db.commit()
    return get_appointment(db, ctx, appt.id)
