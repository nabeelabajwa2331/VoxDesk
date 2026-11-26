"""Conversions between database values and the JSON shapes in frontend/src/types/domain.ts.

Every API response builder should go through these, so the frontend never sees a shape it
does not expect:

- Money is NUMERIC(12,2) -> Python Decimal. Pydantic/FastAPI would send Decimal as a JSON
  *string* ("1500.00"); the frontend types say `price: number`. Use `money()`.
- TIME columns come back as 10:00:00; the frontend uses "HH:mm". Use `hhmm()`.
- Several columns are nullable where the frontend type is a plain `string` (Business.phone,
  .email, .address; User.phone; StaffMember.email; ReceptionistConfig.escalation.transferNumber).
  Use `text()` so the frontend gets "" instead of null.
- WeeklyHours is a 7-item array, index 0 = Sunday, null = closed; the database has one row per
  open weekday. Use `weekly_hours_out()` / `weekly_hours_in()`.
- FAQ ids created in the browser before saving are not database ids. Use `plan_faq_sync()`.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Protocol

CENT = Decimal("0.01")
MAX_MONEY = Decimal("9999999999.99")  # NUMERIC(12,2)


# --- money -------------------------------------------------------------------------------

def money(value: Decimal | None) -> float | None:
    """Decimal from the database -> JSON number. Two decimal places are exact in a float's
    shortest repr (1500.5 -> 1500.5), so no precision is lost for display."""
    return None if value is None else float(value)


def parse_money(value: float | int | str) -> Decimal:
    """JSON number from the frontend -> Decimal for NUMERIC(12,2). Goes through str() so
    0.1 stays 0.10 rather than 0.1000000000000000055…. Raises ValueError for anything that is not a storable amount."""
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():  # Python's JSON parser accepts NaN and Infinity
            raise ValueError
        amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError(f"Not an amount of money: {value!r}") from None
    if abs(amount) > MAX_MONEY:
        raise ValueError(f"Amount is too large: {value!r}")
    return amount


# --- time of day ---------------------------------------------------------------------------

def hhmm(value: time) -> str:
    return value.strftime("%H:%M")


def parse_hhmm(value: str) -> time:
    """"09:30" (or "09:30:00") -> time. Raises ValueError on anything else."""
    parts = value.split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError(f"Expected HH:mm, got {value!r}")
    return time(*(int(p) for p in parts))


# --- nullable text -------------------------------------------------------------------------

def text(value: str | None) -> str:
    return value or ""


def nullable_text(value: str | None) -> str | None:
    """Frontend "" or whitespace -> NULL, so optional columns don't fill with empty strings."""
    if value is None:
        return None
    value = value.strip()
    return value or None


# --- weekly hours --------------------------------------------------------------------------

class HoursRow(Protocol):
    weekday: int
    opens_at: time
    closes_at: time


def weekly_hours_out(rows: Iterable[HoursRow]) -> list[dict[str, str] | None]:
    week: list[dict[str, str] | None] = [None] * 7
    for row in rows:
        week[row.weekday] = {"open": hhmm(row.opens_at), "close": hhmm(row.closes_at)}
    return week


def weekly_hours_in(week: Sequence[dict[str, str] | None]) -> list[tuple[int, time, time]]:
    """WeeklyHours -> (weekday, opens_at, closes_at) rows to replace the stored ones with."""
    if len(week) != 7:
        raise ValueError("WeeklyHours must have 7 entries, Sunday first")
    return [
        (weekday, parse_hhmm(day["open"]), parse_hhmm(day["close"]))
        for weekday, day in enumerate(week)
        if day is not None
    ]


# --- receptionist FAQs ---------------------------------------------------------------------

def parse_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


@dataclass
class FaqSyncPlan:
    updates: list[tuple[uuid.UUID, str, str, int]] = field(default_factory=list)  # id, q, a, position
    inserts: list[tuple[str, str, int]] = field(default_factory=list)  # q, a, position
    delete_ids: set[uuid.UUID] = field(default_factory=set)


def plan_faq_sync(existing_ids: Iterable[uuid.UUID], incoming: Sequence[dict[str, Any]]) -> FaqSyncPlan:
    """PUT /receptionist sends the whole FAQ list. Its order becomes `position`.

    - id is one of this business's existing FAQ ids -> update that row.
    - anything else (a browser-made id, another business's id, a repeat) -> insert a new row.
      Never trusting an unknown id also means one tenant can't overwrite another's FAQ.
    - existing ids that are not in the list -> delete.
    """
    existing = set(existing_ids)
    plan = FaqSyncPlan()
    seen: set[uuid.UUID] = set()
    for position, faq in enumerate(incoming):
        question, answer = faq["question"].strip(), faq["answer"].strip()
        faq_id = parse_uuid(faq.get("id"))
        if faq_id in existing and faq_id not in seen:
            seen.add(faq_id)
            plan.updates.append((faq_id, question, answer, position))
        else:
            plan.inserts.append((question, answer, position))
    plan.delete_ids = existing - seen
    return plan
