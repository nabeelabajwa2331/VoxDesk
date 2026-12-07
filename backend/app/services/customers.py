"""Customers of a business. Phones are stored as typed and as E.164 (unique per business)."""

import uuid

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.db.enums import AppointmentStatus, UserRole
from app.models import Appointment, Customer
from app.schemas.catalog import AppointmentOut, CustomerCreate, CustomerOut, CustomerPatch
from app.services.appointments_read import fetch_appointments, visible_appointments
from app.services.auth import AuthContext
from app.services.common import get_owned, now_utc, to_e164

PHONE_TAKEN = "Already used by another customer."


def _phone_conflict() -> ApiError:
    return ApiError(409, "CONFLICT", "A customer with this phone number already exists.", {"phone": PHONE_TAKEN})


def _customers_query(ctx: AuthContext) -> Select:
    """Customers with appointment stats, limited to what the caller may see.

    Stats count non-cancelled appointments; for STAFF only their own appointments count,
    and they only see customers they have (had) an appointment with.
    """
    now = now_utc()
    a = Appointment
    stats = select(
        a.customer_id,
        func.count().label("n"),
        func.max(a.starts_at).filter(a.starts_at <= now).label("last"),
        func.min(a.starts_at).filter(a.starts_at > now).label("next"),
    ).where(a.business_id == ctx.business_id, a.status != AppointmentStatus.CANCELLED)
    if ctx.role == UserRole.STAFF:
        stats = stats.where(a.staff_id == ctx.staff_id)
    stats = stats.group_by(a.customer_id).subquery()

    stmt = (
        select(Customer, stats.c.n, stats.c.last, stats.c.next)
        .outerjoin(stats, stats.c.customer_id == Customer.id)
        .where(Customer.business_id == ctx.business_id)
    )
    if ctx.role == UserRole.STAFF:
        mine = select(a.customer_id).where(a.business_id == ctx.business_id, a.staff_id == ctx.staff_id)
        stmt = stmt.where(Customer.id.in_(mine))
    return stmt


def _out(ctx: AuthContext, c: Customer, n: int | None, last, next_) -> CustomerOut:
    is_staff = ctx.role == UserRole.STAFF
    return CustomerOut(
        id=c.id,
        business_id=c.business_id,
        name=c.name,
        phone=None if is_staff else c.phone,
        email=None if is_staff else c.email,
        notes=c.notes,
        created_at=c.created_at,
        appointment_count=n or 0,
        last_appointment_at=last,
        next_appointment_at=next_,
    )


def list_customers(db: Session, ctx: AuthContext, search: str | None) -> list[CustomerOut]:
    stmt = _customers_query(ctx)
    term = (search or "").strip().lower().replace(" ", "")
    if term:
        conditions = [func.replace(func.lower(Customer.name), " ", "").contains(term, autoescape=True)]
        if ctx.role != UserRole.STAFF:  # staff can't search by a phone they can't see
            conditions.append(func.regexp_replace(Customer.phone, r"\s", "", "g").contains(term, autoescape=True))
            conditions.append(Customer.phone_e164.contains(term, autoescape=True))
        stmt = stmt.where(or_(*conditions))
    rows = db.execute(stmt.order_by(func.lower(Customer.name))).all()
    return [_out(ctx, *row) for row in rows]


def get_customer(db: Session, ctx: AuthContext, customer_id: uuid.UUID) -> CustomerOut:
    row = db.execute(_customers_query(ctx).where(Customer.id == customer_id)).first()
    if row is None:
        raise not_found("Customer")
    return _out(ctx, *row)


def customer_history(db: Session, ctx: AuthContext, customer_id: uuid.UUID) -> list[AppointmentOut]:
    stmt = visible_appointments(ctx).where(Appointment.customer_id == customer_id).order_by(Appointment.starts_at.desc())
    return fetch_appointments(db, ctx, stmt)


def _check_phone_free(db: Session, business_id: uuid.UUID, e164: str, exclude_id: uuid.UUID | None = None) -> None:
    stmt = select(Customer.id).where(Customer.business_id == business_id, Customer.phone_e164 == e164)
    if exclude_id:
        stmt = stmt.where(Customer.id != exclude_id)
    if db.scalars(stmt).first():
        raise _phone_conflict()


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:  # lost a race on the unique phone
        db.rollback()
        raise _phone_conflict() from None


def create_customer(db: Session, ctx: AuthContext, body: CustomerCreate) -> CustomerOut:
    e164 = to_e164(body.phone, ctx.business.default_country)
    _check_phone_free(db, ctx.business_id, e164)
    customer = Customer(
        business_id=ctx.business_id, name=body.name, phone=body.phone, phone_e164=e164, email=body.email, notes=body.notes
    )
    db.add(customer)
    _commit(db)
    return get_customer(db, ctx, customer.id)


def update_customer(db: Session, ctx: AuthContext, customer_id: uuid.UUID, body: CustomerPatch) -> CustomerOut:
    customer = get_owned(db, Customer, customer_id, ctx.business_id, "Customer")
    sent = body.model_fields_set
    if "name" in sent and body.name is not None:
        customer.name = body.name
    if "phone" in sent and body.phone is not None:
        e164 = to_e164(body.phone, ctx.business.default_country)
        _check_phone_free(db, ctx.business_id, e164, exclude_id=customer.id)
        customer.phone, customer.phone_e164 = body.phone, e164
    if "email" in sent:
        customer.email = body.email
    if "notes" in sent:
        customer.notes = body.notes
    _commit(db)
    return get_customer(db, ctx, customer.id)
