"""Reading appointments in the frontend's Appointment shape, scoped to what the caller may see."""

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import Session, joinedload

from app.db.enums import AppointmentStatus, CancellationStatus, UserRole
from app.models import Appointment, CancellationRequest
from app.schemas.catalog import AppointmentOut
from app.services.auth import AuthContext


def open_request_exists():
    return (
        exists()
        .where(CancellationRequest.appointment_id == Appointment.id, CancellationRequest.status == CancellationStatus.OPEN)
        .label("cancel_requested")
    )


def visible_appointments(ctx: AuthContext) -> Select:
    """This business's appointments; STAFF see only their own."""
    stmt = (
        select(Appointment, open_request_exists())
        .options(joinedload(Appointment.customer), joinedload(Appointment.staff), joinedload(Appointment.service))
        .where(Appointment.business_id == ctx.business_id)
    )
    if ctx.role == UserRole.STAFF:
        stmt = stmt.where(Appointment.staff_id == ctx.staff_id)
    return stmt


def appointment_out(a: Appointment, cancel_requested: bool, role: UserRole) -> AppointmentOut:
    is_staff = role == UserRole.STAFF
    return AppointmentOut(
        id=a.id,
        business_id=a.business_id,
        customer_id=a.customer_id,
        customer_name=a.customer.name,
        customer_phone=None if is_staff else a.customer.phone,
        staff_id=a.staff_id,
        staff_name=a.staff.name,
        service_id=a.service_id,
        service_name=a.service.name,
        start=a.starts_at,
        end=a.ends_at,
        status=a.status,
        source=a.source,
        price=None if is_staff else float(a.price),
        notes=f"Cancelled: {a.cancel_reason}" if a.status == AppointmentStatus.CANCELLED and a.cancel_reason else a.notes,
        customer_notes=a.customer.notes,
        cancel_requested=bool(cancel_requested),
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def fetch_appointments(db: Session, ctx: AuthContext, stmt: Select) -> list[AppointmentOut]:
    rows = db.execute(stmt).unique().all()
    return [appointment_out(a, requested, ctx.role) for a, requested in rows]
