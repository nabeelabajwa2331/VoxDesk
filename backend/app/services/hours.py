"""Weekly hours stored as one row per open weekday <-> frontend WeeklyHours (7 entries, Sunday first)."""

from collections.abc import Callable, Iterable
from datetime import time
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.schemas.common import DayHours


class HoursRow(Protocol):
    weekday: int
    opens_at: time
    closes_at: time


def hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def week_out(rows: Iterable[HoursRow]) -> list[DayHours | None]:
    week: list[DayHours | None] = [None] * 7
    for row in rows:
        week[row.weekday] = DayHours(open=hhmm(row.opens_at), close=hhmm(row.closes_at))
    return week


def replace_week(db: Session, rows: list[Any], week: list[DayHours | None], make_row: Callable[..., Any]) -> None:
    """Replace a delete-orphan collection of hours rows with `week`."""
    rows.clear()
    db.flush()  # delete old rows before inserting rows with the same (owner, weekday) keys
    for weekday, day in enumerate(week):
        if day:
            rows.append(make_row(weekday=weekday, opens_at=time.fromisoformat(day.open), closes_at=time.fromisoformat(day.close)))
