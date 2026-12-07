"""Owner analytics for a date range (business time zone), plus the same-length period before it.

Rules match the demo API: revenue counts CONFIRMED and COMPLETED appointments; the
cancellation rate is cancelled / all appointments in the period; utilisation is booked
minutes / working minutes from each staff member's weekly hours.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.errors import validation
from app.db.enums import AppointmentStatus
from app.models import Appointment, Service, Staff
from app.schemas.workspace import AnalyticsOut, DailyPoint, PeriodSummary, ServiceStat, StaffStat
from app.services.auth import AuthContext
from app.services.availability import weekday_index
from app.services.common import local_day_bounds

MAX_DAYS = 366
EARNS = (AppointmentStatus.CONFIRMED, AppointmentStatus.COMPLETED)
CANCELLED = AppointmentStatus.CANCELLED


def _rate(rows) -> float:
    return sum(1 for r in rows if r.status == CANCELLED) / len(rows) if rows else 0.0


def _revenue(rows) -> float:
    return float(sum(r.price for r in rows if r.status in EARNS))


def _minutes(t) -> int:
    return t.hour * 60 + t.minute


def get_analytics(db: Session, ctx: AuthContext, from_: date, to: date) -> AnalyticsOut:
    if to < from_:
        raise validation("The end date must be on or after the start date.", {"to": "Must be on or after the start date."})
    days = (to - from_).days + 1
    if days > MAX_DAYS:
        raise validation(f"Pick at most {MAX_DAYS} days.", {"to": "Range too long."})

    tz = ctx.business.time_zone
    zone = ZoneInfo(tz)
    prev_from = from_ - timedelta(days=days)
    window_start, _ = local_day_bounds(prev_from, tz)
    current_start, _ = local_day_bounds(from_, tz)
    _, window_end = local_day_bounds(to, tz)

    a = Appointment
    rows = db.execute(
        select(a.starts_at, a.ends_at, a.status, a.price, a.service_id, a.staff_id).where(
            a.business_id == ctx.business_id, a.starts_at >= window_start, a.starts_at < window_end
        )
    ).all()
    current = [r for r in rows if r.starts_at >= current_start]
    previous = [r for r in rows if r.starts_at < current_start]

    def local_day(moment: datetime) -> date:
        return moment.astimezone(zone).date()

    by_day = defaultdict(list)
    for r in current:
        by_day[local_day(r.starts_at)].append(r)
    daily = []
    for i in range(days):
        d = from_ + timedelta(days=i)
        xs = by_day[d]
        daily.append(DailyPoint(date=d, booked=sum(1 for r in xs if r.status != CANCELLED), cancelled=sum(1 for r in xs if r.status == CANCELLED), revenue=_revenue(xs)))

    services = db.scalars(select(Service).where(Service.business_id == ctx.business_id)).all()
    service_stats = []
    for s in services:
        xs = [r for r in current if r.service_id == s.id and r.status != CANCELLED]
        service_stats.append(ServiceStat(service_id=s.id, name=s.name, count=len(xs), revenue=_revenue(xs)))
    service_stats.sort(key=lambda x: x.revenue, reverse=True)

    staff = db.scalars(select(Staff).options(selectinload(Staff.working_hours)).where(Staff.business_id == ctx.business_id)).all()
    staff_stats = []
    for s in staff:
        xs = [r for r in current if r.staff_id == s.id]
        live = [r for r in xs if r.status != CANCELLED]
        hours = {h.weekday: _minutes(h.closes_at) - _minutes(h.opens_at) for h in s.working_hours}
        available = sum(hours.get(weekday_index(from_ + timedelta(days=i)), 0) for i in range(days))
        booked = sum((r.ends_at - r.starts_at).total_seconds() / 60 for r in live)
        staff_stats.append(
            StaffStat(
                staff_id=s.id,
                name=s.name,
                title=s.title,
                count=len(live),
                revenue=_revenue(xs),
                cancellation_rate=_rate(xs),
                utilisation=min(1.0, booked / available) if available else 0.0,
            )
        )
    staff_stats.sort(key=lambda x: x.revenue, reverse=True)

    return AnalyticsOut(
        from_=from_,
        to=to,
        appointments=len(current),
        confirmed=sum(1 for r in current if r.status in EARNS),
        cancellations=sum(1 for r in current if r.status == CANCELLED),
        cancellation_rate=_rate(current),
        revenue=_revenue(current),
        previous=PeriodSummary(appointments=len(previous), revenue=_revenue(previous), cancellation_rate=_rate(previous)),
        daily=daily,
        services=service_stats,
        staff=staff_stats,
    )
