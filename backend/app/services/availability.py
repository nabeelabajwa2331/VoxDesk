"""Free slots: staff working hours minus breaks, time off and existing appointments.

Times are worked out in the business time zone (so 10:00 means 10:00 at the salon,
DST included) and compared as UTC instants. The database's no-overlap constraint is the
final guard against double booking; this only decides what to offer.
"""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.enums import AppointmentStatus
from app.models import Appointment, Business, Service, Staff, StaffService, StaffTimeOff
from app.schemas.booking import SlotOut
from app.services.common import local_day_bounds, now_utc

SLOT_STEP = timedelta(minutes=15)
MIN_LEAD = timedelta(minutes=15)  # no slots starting sooner than this from now


def weekday_index(day: date) -> int:
    """0 = Sunday, matching the frontend and the *_hours tables."""
    return (day.weekday() + 1) % 7


def at(day: date, t: time, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, t, tzinfo=zone).astimezone(UTC)


def compute_slots(
    db: Session,
    business: Business,
    service: Service,
    day: date,
    staff_id: uuid.UUID | None = None,
    exclude_appointment_id: uuid.UUID | None = None,
    duration: timedelta | None = None,
) -> list[SlotOut]:
    if not service.is_active:
        return []
    duration = duration or timedelta(minutes=service.duration_min)
    zone = ZoneInfo(business.time_zone)
    weekday = weekday_index(day)

    stmt = (
        select(Staff)
        .join(StaffService, (StaffService.staff_id == Staff.id) & (StaffService.service_id == service.id))
        .where(Staff.business_id == business.id, Staff.is_active.is_(True))
        .options(selectinload(Staff.working_hours), selectinload(Staff.breaks))
    )
    if staff_id:
        stmt = stmt.where(Staff.id == staff_id)
    staff = db.scalars(stmt).all()
    if not staff:
        return []
    ids = [s.id for s in staff]

    day_start, day_end = local_day_bounds(day, business.time_zone)
    busy: dict[uuid.UUID, list[tuple[datetime, datetime]]] = defaultdict(list)
    appts = select(Appointment.staff_id, Appointment.starts_at, Appointment.ends_at).where(
        Appointment.staff_id.in_(ids),
        Appointment.status != AppointmentStatus.CANCELLED,
        Appointment.starts_at < day_end,
        Appointment.ends_at > day_start,
    )
    if exclude_appointment_id:
        appts = appts.where(Appointment.id != exclude_appointment_id)
    for sid, start, end in db.execute(appts):
        busy[sid].append((start, end))
    for sid, start, end in db.execute(
        select(StaffTimeOff.staff_id, StaffTimeOff.starts_at, StaffTimeOff.ends_at).where(
            StaffTimeOff.staff_id.in_(ids), StaffTimeOff.starts_at < day_end, StaffTimeOff.ends_at > day_start
        )
    ):
        busy[sid].append((start, end))

    earliest = now_utc() + MIN_LEAD
    slots: list[SlotOut] = []
    for s in staff:
        hours = next((h for h in s.working_hours if h.weekday == weekday), None)
        if hours is None:
            continue
        blocks = busy[s.id] + [
            (at(day, b.starts_at, zone), at(day, b.ends_at, zone)) for b in s.breaks if b.weekday in (None, weekday)
        ]
        t, close = at(day, hours.opens_at, zone), at(day, hours.closes_at, zone)
        while t + duration <= close:
            end = t + duration
            if t >= earliest and not any(b_start < end and t < b_end for b_start, b_end in blocks):
                slots.append(SlotOut(start=t, end=end, staff_id=s.id, staff_name=s.name))
            t += SLOT_STEP
    slots.sort(key=lambda x: (x.start, x.staff_name))
    return slots


def is_slot_free(
    db: Session,
    business: Business,
    service: Service,
    staff_id: uuid.UUID,
    start: datetime,
    exclude_appointment_id: uuid.UUID | None = None,
    duration: timedelta | None = None,
) -> bool:
    """True if `start` is one of the offered slots for this staff member (hours, grid, lead time, no clash)."""
    day = start.astimezone(ZoneInfo(business.time_zone)).date()
    slots = compute_slots(db, business, service, day, staff_id, exclude_appointment_id, duration)
    return any(slot.start == start for slot in slots)
