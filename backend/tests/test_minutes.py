"""AI receptionist minutes: plans, extra minutes, the trial, charging calls, enforcement."""

import threading
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.db.enums import CallMode, CallOutcome, MinuteGrantKind, PaymentMethod, PaymentPurpose, PaymentStatus, Plan
from app.models import Call, MinuteGrant, Payment, Subscription
from app.services import minutes
from app.services.payments import bank_transfer
from app.services.payments.entitlement import add_months, effective_plan
from tests.test_billing import owner_notifications


def transfer(**item) -> dict:
    return {
        "transactionReference": f"TXN{uuid.uuid4().hex[:10]}", "paidOn": date.today().isoformat(),
        "payerName": "Sara Malik", "payerBank": "Meezan Bank", **item,
    }


def buy(db, tenant, **item) -> dict:
    r = tenant.owner.post("/api/billing/bank-transfers", json=transfer(**item))
    assert r.status_code == 201, r.text
    bank_transfer.approve(db, uuid.UUID(r.json()["id"]), "Test Admin")
    return r.json()


def finished_call(db, business_id, seconds: int, started: datetime | None = None) -> Call:
    """A call that just ended after `seconds`, charged like the voice agent does."""
    started = started or datetime.now(UTC) - timedelta(seconds=seconds)
    call = Call(
        business_id=business_id, mode=CallMode.BROWSER_TEST, room_name=f"t-{uuid.uuid4().hex}", outcome=CallOutcome.INFO,
        started_at=started, ended_at=started + timedelta(seconds=seconds), duration_seconds=seconds,
    )
    db.add(call)
    db.flush()
    minutes.charge_call(db, call)
    db.commit()
    return call


def left(db, business_id) -> minutes.Balance:
    db.expire_all()
    return minutes.balance(db, business_id)


# --- Plans and prices -------------------------------------------------------------------


def test_plans_and_prices_come_from_the_server(make_tenant):
    t = make_tenant()
    body = t.owner.get("/api/billing/plans").json()
    assert [(p["plan"], p["minutes"], p["price"]) for p in body["plans"]] == [
        ("STARTER", 300, 6999), ("PRO", 500, 10999), ("PROFESSIONAL", 1000, 19999),
    ]
    assert body["extraMinutePrice"] == 25 and body["trialMinutes"] == 10 and body["minExtraMinutes"] == 30
    assert t.receptionist.get("/api/billing/plans").status_code == 403


@pytest.mark.parametrize(("plan", "price", "included"), [("STARTER", 6999, 300), ("PRO", 10999, 500), ("PROFESSIONAL", 19999, 1000)])
def test_buying_a_plan_sets_its_price_and_minutes(db, make_tenant, plan, price, included):
    t = make_tenant()
    p = buy(db, t, purpose="PLAN", plan=plan)
    assert p["amount"] == price and p["plan"] == plan and p["purpose"] == "PLAN"
    assert effective_plan(db, t.business_id) == Plan(plan)
    sub = t.owner.get("/api/billing/subscription").json()
    assert sub["plan"] == plan and sub["minutes"]["included"] == included and sub["minutes"]["remaining"] == included
    assert sub["priceLabel"] == f"Rs {price:,} / month"
    # Every paid plan unlocks the paid features.
    assert t.owner.post("/api/services", json={"name": "Facial", "durationMin": 45, "price": 3000}).status_code == 201


def test_extra_minutes_cost_25_each_and_never_come_from_the_client(db, make_tenant):
    t = make_tenant()
    r = t.owner.post("/api/billing/bank-transfers", json=transfer(purpose="MINUTES", minutes=120, amount=1, plan="PRO"))
    assert r.status_code == 201 and r.json()["amount"] == 3000 and r.json()["minutes"] == 120 and "plan" not in r.json()
    bank_transfer.approve(db, uuid.UUID(r.json()["id"]), "Test Admin")
    b = left(db, t.business_id)
    assert b.plan == Plan.FREE and b.extra_left == 120 * 60  # minutes alone don't make a plan
    assert effective_plan(db, t.business_id) == Plan.FREE
    assert "Bank transfer confirmed" in owner_notifications(db, t.business_id)


@pytest.mark.parametrize("item", [{"purpose": "MINUTES", "minutes": 29}, {"purpose": "MINUTES", "minutes": 5001},
                                  {"purpose": "MINUTES"}, {"purpose": "PLAN", "plan": "FREE"}])
def test_invalid_purchases_are_refused(make_tenant, item):
    assert make_tenant().owner.post("/api/billing/bank-transfers", json=transfer(**item)).status_code == 422


def test_rejected_minutes_transfer_adds_nothing(db, make_tenant):
    t = make_tenant()
    r = t.owner.post("/api/billing/bank-transfers", json=transfer(purpose="MINUTES", minutes=50)).json()
    bank_transfer.reject(db, uuid.UUID(r["id"]), "Test Admin", "No matching credit")
    assert left(db, t.business_id).extra_left == 0


# --- Trial ------------------------------------------------------------------------------


def test_sign_up_gives_the_trial_once(db, make_tenant):
    from app.services.onboarding import create_business_with_owner

    business, _, _ = create_business_with_owner(
        db, business_name="Trial Salon", owner_name="Owner", email=f"trial-{uuid.uuid4().hex[:8]}@example.com",
        password="test-password-1", verified=True,
    )
    db.commit()
    minutes.grant_trial(db, business.id)  # again: ignored
    db.commit()
    assert left(db, business.id).extra_left == 10 * 60
    assert db.scalar(select(MinuteGrant.kind).where(MinuteGrant.business_id == business.id)) == MinuteGrantKind.TRIAL


# --- Charging calls ---------------------------------------------------------------------


def test_calls_use_plan_minutes_first_then_extra_then_are_unbilled(db, make_tenant):
    t = make_tenant()
    buy(db, t, purpose="PLAN", plan="STARTER")
    buy(db, t, purpose="MINUTES", minutes=30)
    a = finished_call(db, t.business_id, 299 * 60)
    assert (a.plan_seconds, a.extra_seconds, a.unbilled_seconds) == (299 * 60, 0, 0)
    b = finished_call(db, t.business_id, 5 * 60)  # 1 plan minute left, then 4 extra
    assert (b.plan_seconds, b.extra_seconds, b.unbilled_seconds) == (60, 240, 0)
    c = finished_call(db, t.business_id, 30 * 60)  # 26 extra minutes left
    assert (c.plan_seconds, c.extra_seconds, c.unbilled_seconds) == (0, 26 * 60, 4 * 60)
    bal = left(db, t.business_id)
    assert bal.remaining == 0 and bal.plan_used == 300 * 60 and bal.extra_left == 0
    assert minutes.call_allowance(db, t.business_id) == (0, True)


def test_charging_twice_changes_nothing(db, make_tenant):
    t = make_tenant()
    minutes.grant_trial(db, t.business_id)
    db.commit()
    call = finished_call(db, t.business_id, 90)
    minutes.charge_call(db, call)
    db.commit()
    assert left(db, t.business_id).extra_left == 600 - 90


def test_plan_minutes_reset_each_period_but_extra_minutes_stay(db, make_tenant):
    t = make_tenant()
    buy(db, t, purpose="PLAN", plan="STARTER")
    buy(db, t, purpose="MINUTES", minutes=40)
    payment = db.scalars(select(Payment).where(Payment.business_id == t.business_id, Payment.purpose == PaymentPurpose.PLAN)).one()
    # Move the paid period into the past and buy the next month: a fresh period.
    past_start = datetime.now(UTC) - timedelta(days=40)
    payment.period_start, payment.period_end = past_start, add_months(past_start)
    db.get(Subscription, t.business_id).current_period_end = payment.period_end
    db.commit()
    # A call charged during that old period.
    db.add(Call(business_id=t.business_id, mode=CallMode.BROWSER_TEST, room_name=f"t-{uuid.uuid4().hex}", duration_seconds=50 * 60,
                plan_seconds=50 * 60, billed_at=past_start + timedelta(days=1)))
    db.commit()
    buy(db, t, purpose="PLAN", plan="STARTER")
    bal = left(db, t.business_id)
    assert bal.plan_used == 0 and bal.plan_left == 300 * 60 and bal.extra_left == 40 * 60


def test_a_new_plan_bought_mid_period_starts_after_the_current_one(db, make_tenant):
    t = make_tenant()
    buy(db, t, purpose="PLAN", plan="STARTER")
    buy(db, t, purpose="PLAN", plan="PROFESSIONAL")
    sub = t.owner.get("/api/billing/subscription").json()
    assert sub["plan"] == "STARTER" and sub["nextPlan"] == "PROFESSIONAL" and sub["minutes"]["included"] == 300


def test_owner_is_warned_when_running_low_and_when_out(db, make_tenant):
    t = make_tenant()
    buy(db, t, purpose="PLAN", plan="STARTER")
    finished_call(db, t.business_id, 230 * 60)  # 70 left: above 20% (60)
    assert "AI receptionist minutes running low" not in owner_notifications(db, t.business_id)
    finished_call(db, t.business_id, 15 * 60)  # 55 left
    assert owner_notifications(db, t.business_id).count("AI receptionist minutes running low") == 1
    finished_call(db, t.business_id, 5 * 60)
    assert owner_notifications(db, t.business_id).count("AI receptionist minutes running low") == 1
    finished_call(db, t.business_id, 60 * 60)
    assert owner_notifications(db, t.business_id).count("AI receptionist minutes used up") == 1
    finished_call(db, t.business_id, 60)  # already at zero: no repeat
    assert owner_notifications(db, t.business_id).count("AI receptionist minutes used up") == 1


def test_calls_ending_together_cannot_spend_the_same_minutes(db, make_tenant):
    from app.db import new_session

    t = make_tenant()
    minutes.grant_trial(db, t.business_id)  # 10 minutes
    ids = []
    for _ in range(2):
        call = Call(business_id=t.business_id, mode=CallMode.BROWSER_TEST, room_name=f"t-{uuid.uuid4().hex}",
                    started_at=datetime.now(UTC), duration_seconds=8 * 60)
        db.add(call)
        db.flush()
        ids.append(call.id)
    db.commit()
    barrier = threading.Barrier(2)

    def charge(call_id):
        with new_session() as s:
            call = s.get(Call, call_id)
            barrier.wait()
            minutes.charge_call(s, call)
            s.commit()

    threads = [threading.Thread(target=charge, args=(i,)) for i in ids]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    db.expire_all()
    charged = [db.get(Call, i) for i in ids]
    assert sum(c.extra_seconds for c in charged) == 600
    assert sum(c.unbilled_seconds for c in charged) == 16 * 60 - 600


def test_admin_can_give_and_take_back_minutes(db, make_tenant):
    t = make_tenant()
    assert minutes.adjust(db, t.business_id, 20, "Call dropped", "Test Admin").extra_left == 20 * 60
    assert minutes.adjust(db, t.business_id, -5, "Correction", "Test Admin").extra_left == 15 * 60
    with pytest.raises(ValueError):
        minutes.adjust(db, t.business_id, -100, "Too many", "Test Admin")
    with pytest.raises(ValueError):
        minutes.adjust(db, t.business_id, 5, " ", "Test Admin")


def test_usage_report_counts_minutes_and_income(db, make_tenant):
    t = make_tenant()
    buy(db, t, purpose="PLAN", plan="PRO")
    finished_call(db, t.business_id, 120)
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = {r.business: r for r in minutes.usage_report(db, start, add_months(start))}
    db.expire_all()
    from app.models import Business

    row = rows[db.get(Business, t.business_id).name]
    assert row.plan == "Pro" and row.calls == 1 and row.minutes == 2 and row.revenue_paisa == 1099900


def test_legacy_pro_payments_keep_500_minutes(db, make_tenant):
    t = make_tenant()
    now = datetime.now(UTC)
    db.add(Payment(business_id=t.business_id, method=PaymentMethod.BANK_TRANSFER, status=PaymentStatus.SUCCEEDED,
                   amount_paisa=499900, plan=Plan.PRO, transaction_reference=f"OLD{uuid.uuid4().hex[:8]}",
                   period_start=now - timedelta(days=3), period_end=add_months(now - timedelta(days=3))))
    db.commit()
    assert left(db, t.business_id).plan_included == 500 * 60


# --- What the AI does when minutes run out ------------------------------------------------


def test_message_only_mode_blocks_booking(db, salon):
    from app.services import ai_receptionist as rx
    from tests.test_ai_receptionist import book, load, tomorrow

    used_up = load(db, salon, minutes_used_up=True)
    assert "minutes are used up" in rx.build_instructions(used_up)
    result, _ = book(db, salon, salon=used_up)
    assert result["ok"] is False and "Take a message" in result["error"]
    assert rx.check_availability(db, used_up, salon.service_id, tomorrow())["ok"] is False


from tests.test_ai_receptionist import salon  # noqa: E402,F401  (fixture)
