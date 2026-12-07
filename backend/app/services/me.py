"""The staff portal: a STAFF member's own schedule and profile."""

import re
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.errors import ApiError, validation
from app.models import Appointment, NotificationPreference, Service, Staff, StaffService, StaffTimeOff, User
from app.schemas.booking import LabelledRange, ProfilePatch, ScheduleDay, StaffProfileOut, StaffScheduleOut, TimeRange
from app.schemas.session import NotificationPreferences, UserOut
from app.services.appointments_read import fetch_appointments, visible_appointments
from app.services.auth import AuthContext
from app.services.availability import at, weekday_index
from app.services.catalog import services_out
from app.services.common import local_day_bounds
from app.services.staff import staff_out

MAX_SCHEDULE_DAYS = 62


def _my_staff(db: Session, ctx: AuthContext) -> Staff:
    return db.scalars(
        select(Staff).options(selectinload(Staff.working_hours), selectinload(Staff.breaks)).where(Staff.id == ctx.staff_id)
    ).one()


def schedule(db: Session, ctx: AuthContext, from_: date, to: date) -> StaffScheduleOut:
    if to < from_:
        raise validation("The end date must be on or after the start date.", {"to": "Must be on or after the start date."})
    if (to - from_).days >= MAX_SCHEDULE_DAYS:
        raise validation(f"Ask for at most {MAX_SCHEDULE_DAYS} days at a time.", {"to": "Range too long."})

    staff = _my_staff(db, ctx)
    tz = ctx.business.time_zone
    zone = ZoneInfo(tz)
    range_start, _ = local_day_bounds(from_, tz)
    _, range_end = local_day_bounds(to, tz)
    time_off = db.scalars(
        select(StaffTimeOff).where(
            StaffTimeOff.staff_id == staff.id, StaffTimeOff.starts_at < range_end, StaffTimeOff.ends_at > range_start
        )
    ).all()

    days: list[ScheduleDay] = []
    day = from_
    while day <= to:
        weekday = weekday_index(day)
        hours = next((h for h in staff.working_hours if h.weekday == weekday), None)
        day_start, day_end = local_day_bounds(day, tz)
        days.append(
            ScheduleDay(
                date=day,
                hours=TimeRange(start=at(day, hours.opens_at, zone), end=at(day, hours.closes_at, zone)) if hours else None,
                breaks=[
                    LabelledRange(start=at(day, b.starts_at, zone), end=at(day, b.ends_at, zone), label=b.label)
                    for b in staff.breaks
                    if hours and b.weekday in (None, weekday)
                ],
                unavailable=[
                    LabelledRange(start=max(t.starts_at, day_start), end=min(t.ends_at, day_end), label=t.label)
                    for t in time_off
                    if t.starts_at < day_end and t.ends_at > day_start
                ],
            )
        )
        day += timedelta(days=1)

    appts = fetch_appointments(
        db,
        ctx,
        visible_appointments(ctx)
        .where(Appointment.ends_at > range_start, Appointment.starts_at < range_end)
        .order_by(Appointment.starts_at),
    )
    return StaffScheduleOut(staff_id=staff.id, days=days, appointments=appts)


def _notifications(db: Session, ctx: AuthContext) -> NotificationPreferences:
    """The member's own settings, or the business defaults if they never changed them."""
    pref = db.get(NotificationPreference, ctx.membership.id)
    if pref:
        return NotificationPreferences(
            new_booking=pref.new_booking, cancellation=pref.cancellation, daily_summary=pref.daily_summary, channel=pref.channel
        )
    b = ctx.business
    return NotificationPreferences(
        new_booking=b.notify_new_booking, cancellation=b.notify_cancellation, daily_summary=b.notify_daily_summary, channel=b.notify_channel
    )


def profile(db: Session, ctx: AuthContext) -> StaffProfileOut:
    staff = _my_staff(db, ctx)
    services = db.scalars(
        select(Service).join(StaffService, StaffService.service_id == Service.id).where(StaffService.staff_id == staff.id).order_by(Service.name)
    ).all()
    user = UserOut(
        id=ctx.user.id,
        business_id=ctx.business_id,
        name=ctx.user.name,
        email=ctx.user.email,
        phone=ctx.user.phone or "",
        role=ctx.role,
        staff_id=ctx.staff_id,
    )
    return StaffProfileOut(
        user=user, staff=staff_out(db, ctx, staff), services=services_out(db, list(services)), notifications=_notifications(db, ctx)
    )


def update_profile(db: Session, ctx: AuthContext, body: ProfilePatch) -> StaffProfileOut:
    staff = db.get(Staff, ctx.staff_id)
    sent = body.model_fields_set
    if "phone" in sent and body.phone is not None:
        ctx.user.phone = staff.phone = body.phone
    if "email" in sent and body.email is not None:
        if not re.match(r"^\S+@\S+\.\S+$", body.email):
            raise validation("Enter a valid email.", {"email": "Enter a valid email."})
        taken = db.scalars(select(User.id).where(User.email == body.email, User.id != ctx.user.id)).first()
        if taken:
            raise ApiError(409, "CONFLICT", "This email is already used by another account.", {"email": "Already in use."})
        ctx.user.email = staff.email = body.email  # it is also their sign-in email
    if "notifications" in sent and body.notifications is not None:
        n = body.notifications
        pref = db.get(NotificationPreference, ctx.membership.id) or NotificationPreference(membership_id=ctx.membership.id)
        pref.new_booking, pref.cancellation, pref.daily_summary, pref.channel = n.new_booking, n.cancellation, n.daily_summary, n.channel
        db.add(pref)
    db.commit()
    return profile(db, ctx)
