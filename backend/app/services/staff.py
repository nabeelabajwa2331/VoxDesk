"""Staff members and the services they offer."""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.db.enums import AppointmentStatus
from app.models import Appointment, BusinessMembership, Service, Staff, StaffInvitation, StaffService, StaffWorkingHours
from app.schemas.catalog import StaffCreate, StaffOut, StaffPatch
from app.services.auth import AuthContext
from app.services.common import check_ids_owned, get_owned, local_day_bounds, local_today, now_utc
from app.services.hours import replace_week, week_out


def set_staff_services(db: Session, business_id: uuid.UUID, staff_id: uuid.UUID, service_ids: list[uuid.UUID]) -> None:
    service_ids = check_ids_owned(db, Service, service_ids, business_id, "serviceIds", "service")
    db.execute(delete(StaffService).where(StaffService.staff_id == staff_id))
    db.add_all(StaffService(business_id=business_id, staff_id=staff_id, service_id=s) for s in service_ids)


def staff_out_many(db: Session, ctx: AuthContext, staff: list[Staff]) -> list[StaffOut]:
    if not staff:
        return []
    ids = [s.id for s in staff]

    login = _login_states(db, ids)
    services: dict[uuid.UUID, list[uuid.UUID]] = {i: [] for i in ids}
    for staff_id, service_id in db.execute(select(StaffService.staff_id, StaffService.service_id).where(StaffService.staff_id.in_(ids))):
        services[staff_id].append(service_id)

    # upcomingCount: future, not cancelled / no-show. monthCount: this month up to today (business time), not cancelled.
    tz = ctx.business.time_zone
    today = local_today(tz)
    month_start, _ = local_day_bounds(today.replace(day=1), tz)
    _, today_end = local_day_bounds(today, tz)
    now = now_utc()
    a = Appointment
    counts = {
        row.staff_id: (row.upcoming, row.month)
        for row in db.execute(
            select(
                a.staff_id,
                func.count().filter(a.status.notin_([AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]), a.starts_at > now).label("upcoming"),
                func.count().filter(a.status != AppointmentStatus.CANCELLED, a.starts_at >= month_start, a.starts_at < today_end).label("month"),
            )
            .where(a.business_id == ctx.business_id, a.staff_id.in_(ids))
            .group_by(a.staff_id)
        )
    }

    return [
        StaffOut(
            id=s.id,
            business_id=s.business_id,
            name=s.name,
            title=s.title,
            phone=s.phone,
            email=s.email or "",
            active=s.is_active,
            service_ids=services[s.id],
            working_hours=week_out(s.working_hours),
            upcoming_count=counts.get(s.id, (0, 0))[0],
            month_count=counts.get(s.id, (0, 0))[1],
            login=login.get(s.id, "NONE"),
        )
        for s in staff
    ]


def _login_states(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """ACTIVE: has an active login; INVITED: an open invitation; otherwise NONE."""
    states: dict[uuid.UUID, str] = {}
    invited = select(StaffInvitation.staff_id).where(
        StaffInvitation.staff_id.in_(ids), StaffInvitation.accepted_at.is_(None), StaffInvitation.revoked_at.is_(None),
        StaffInvitation.expires_at > now_utc(),
    )
    for staff_id in db.scalars(invited):
        states[staff_id] = "INVITED"
    members = select(BusinessMembership.staff_id).where(BusinessMembership.staff_id.in_(ids), BusinessMembership.is_active.is_(True))
    for staff_id in db.scalars(members):
        states[staff_id] = "ACTIVE"
    return states


def staff_out(db: Session, ctx: AuthContext, staff: Staff) -> StaffOut:
    return staff_out_many(db, ctx, [staff])[0]


def list_staff(db: Session, ctx: AuthContext) -> list[StaffOut]:
    staff = db.scalars(
        select(Staff)
        .options(selectinload(Staff.working_hours))
        .where(Staff.business_id == ctx.business_id)
        .order_by(Staff.created_at, Staff.name)
    ).all()
    return staff_out_many(db, ctx, list(staff))


def create_staff(db: Session, ctx: AuthContext, body: StaffCreate) -> StaffOut:
    staff = Staff(business_id=ctx.business_id, name=body.name, title=body.title, phone=body.phone, email=body.email)
    db.add(staff)
    db.flush()
    replace_week(db, staff.working_hours, body.working_hours, StaffWorkingHours)
    set_staff_services(db, ctx.business_id, staff.id, body.service_ids)
    db.commit()
    return staff_out(db, ctx, staff)


def update_staff(db: Session, ctx: AuthContext, staff_id: uuid.UUID, body: StaffPatch) -> StaffOut:
    staff = get_owned(db, Staff, staff_id, ctx.business_id, "Staff member")
    sent = body.model_fields_set
    for field in ("name", "title", "phone"):
        if field in sent and getattr(body, field) is not None:
            setattr(staff, field, getattr(body, field))
    if "email" in sent:
        staff.email = body.email
    if "working_hours" in sent and body.working_hours is not None:
        replace_week(db, staff.working_hours, body.working_hours, StaffWorkingHours)
    if "service_ids" in sent and body.service_ids is not None:
        set_staff_services(db, ctx.business_id, staff.id, body.service_ids)
    db.commit()
    return staff_out(db, ctx, staff)


def set_staff_active(db: Session, ctx: AuthContext, staff_id: uuid.UUID, active: bool) -> StaffOut:
    """Inactive staff can't be booked and can't sign in (their sessions stop resolving)."""
    staff = get_owned(db, Staff, staff_id, ctx.business_id, "Staff member")
    staff.is_active = active
    db.commit()
    return staff_out(db, ctx, staff)
