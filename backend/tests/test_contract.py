import json
import uuid
from datetime import time
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.contract import (
    hhmm,
    money,
    nullable_text,
    parse_hhmm,
    parse_money,
    plan_faq_sync,
    text,
    weekly_hours_in,
    weekly_hours_out,
)
from app.db.idempotency import request_fingerprint


def test_money_is_a_json_number():
    assert json.dumps({"price": money(Decimal("1500.00"))}) == '{"price": 1500.0}'
    assert money(Decimal("2499.50")) == 2499.5
    assert money(None) is None


def test_parse_money_rounds_to_cents_without_float_noise():
    assert parse_money(0.1) == Decimal("0.10")
    assert parse_money(1999.999) == Decimal("2000.00")
    assert parse_money("2500") == Decimal("2500.00")


def test_parse_money_rejects_values_the_database_cannot_store():
    assert parse_money("9999999999.99") == Decimal("9999999999.99")
    for bad in (float("nan"), float("inf"), "abc", "", 99_999_999_999, 1e40):
        with pytest.raises(ValueError):
            parse_money(bad)


def test_times_use_hh_mm():
    assert hhmm(time(9, 5, 30)) == "09:05"
    assert parse_hhmm("09:30") == time(9, 30)
    assert parse_hhmm("09:30:00") == time(9, 30)
    for bad in ("9.30", "", "ab:cd", "25:00"):
        with pytest.raises(ValueError):
            parse_hhmm(bad)


def test_nullable_text():
    assert text(None) == ""
    assert text("x") == "x"
    assert nullable_text("  ") is None
    assert nullable_text(" a@b.pk ") == "a@b.pk"


def test_weekly_hours_round_trip_sunday_first():
    rows = [SimpleNamespace(weekday=1, opens_at=time(10), closes_at=time(20)),
            SimpleNamespace(weekday=6, opens_at=time(11), closes_at=time(18))]
    week = weekly_hours_out(rows)
    assert len(week) == 7
    assert week[0] is None and week[1] == {"open": "10:00", "close": "20:00"}
    assert weekly_hours_in(week) == [(1, time(10), time(20)), (6, time(11), time(18))]
    with pytest.raises(ValueError):
        weekly_hours_in(week[:6])


def test_faq_sync_treats_browser_ids_as_new():
    keep, drop = uuid.uuid4(), uuid.uuid4()
    other_tenant = uuid.uuid4()
    plan = plan_faq_sync(
        [keep, drop],
        [
            {"id": "faq-1732350000000", "question": " Parking? ", "answer": "Yes"},  # made by ReceptionistPage
            {"id": str(keep), "question": "Hours?", "answer": "10-8"},
            {"id": str(other_tenant), "question": "Q", "answer": "A"},  # not ours: insert, never update
            {"id": str(keep), "question": "Dup", "answer": "Dup"},  # repeated id: insert
        ],
    )
    assert plan.updates == [(keep, "Hours?", "10-8", 1)]
    assert plan.inserts == [("Parking?", "Yes", 0), ("Q", "A", 2), ("Dup", "Dup", 3)]
    assert plan.delete_ids == {drop}


def test_fingerprint_ignores_key_order_only():
    a = {"customerId": "c", "start": "2026-11-24T05:00:00Z", "notes": None}
    b = {"notes": None, "start": "2026-11-24T05:00:00Z", "customerId": "c"}
    op = "appointment.create"
    assert request_fingerprint(op, a) == request_fingerprint(op, b)
    assert len(request_fingerprint(op, a)) == 64
    assert request_fingerprint(op, a) != request_fingerprint(op, {**a, "start": "2026-11-24T06:00:00Z"})


def test_fingerprint_includes_the_appointment_being_moved():
    op, body = "appointment.reschedule", {"start": "2026-11-24T05:00:00Z", "staffId": "s"}
    one, two = uuid.uuid4(), uuid.uuid4()
    assert request_fingerprint(op, body, one) != request_fingerprint(op, body, two)
    assert request_fingerprint(op, body, one) == request_fingerprint(op, body, str(one))
