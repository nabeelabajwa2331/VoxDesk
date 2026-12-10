"""Billing: entitlement periods, bank transfers, admin review, daily job, access control."""

import threading
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.db.enums import PaymentMethod, PaymentStatus, Plan, SubscriptionStatus
from app.models import BillingAuditLog, BusinessMembership, Notification, Payment, Subscription
from app.services.payments import bank_transfer
from app.services.payments.entitlement import BillingError, add_months, effective_plan, grant_month

SERVICE = {"name": "Haircut", "durationMin": 30, "price": 1500}


def transfer(ref: str | None = None, paid_on: date | None = None) -> dict:
    return {
        "transactionReference": ref or f"TXN{uuid.uuid4().hex[:10]}",
        "paidOn": (paid_on or date.today()).isoformat(),
        "payerName": "Sara Malik",
        "payerBank": "Meezan Bank",
    }


def submit(tenant, **kw) -> dict:
    r = tenant.owner.post("/api/billing/bank-transfers", json=transfer(**kw))
    assert r.status_code == 201, r.text
    return r.json()


def approve(db, payment_id: str) -> datetime:
    return bank_transfer.approve(db, uuid.UUID(payment_id), "Test Admin")


def subscription(db, business_id) -> Subscription:
    db.expire_all()
    return db.get(Subscription, business_id)


def owner_notifications(db, business_id) -> list[str]:
    db.expire_all()
    return list(db.scalars(
        select(Notification.title).join(BusinessMembership, BusinessMembership.id == Notification.membership_id)
        .where(BusinessMembership.business_id == business_id).order_by(Notification.created_at)
    ))


def audit_actions(db, business_id) -> list[str]:
    db.expire_all()
    return list(db.scalars(
        select(BillingAuditLog.action).where(BillingAuditLog.business_id == business_id).order_by(BillingAuditLog.created_at)
    ))


def set_period_end(db, business_id, end: datetime) -> None:
    row = subscription(db, business_id)
    row.current_period_end = end
    db.commit()


# --- Calendar ------------------------------------------------------------------------


@pytest.mark.parametrize("start,expected", [
    (datetime(2026, 1, 15, 10, tzinfo=UTC), datetime(2026, 2, 15, 10, tzinfo=UTC)),
    (datetime(2026, 1, 31, tzinfo=UTC), datetime(2026, 2, 28, tzinfo=UTC)),
    (datetime(2028, 1, 31, tzinfo=UTC), datetime(2028, 2, 29, tzinfo=UTC)),
    (datetime(2026, 12, 20, tzinfo=UTC), datetime(2027, 1, 20, tzinfo=UTC)),
])
def test_add_months(start, expected):
    assert add_months(start) == expected


# --- Access --------------------------------------------------------------------------


def test_billing_is_owner_only(make_tenant):
    from fastapi.testclient import TestClient

    from app.main import app

    t = make_tenant()
    for path in ("/api/billing/subscription", "/api/billing/payments", "/api/billing/bank-details"):
        assert TestClient(app).get(path).status_code == 401
        assert t.receptionist.get(path).status_code == 403
        assert t.staff.get(path).status_code == 403
        assert t.owner.get(path).status_code == 200
    assert t.receptionist.post("/api/billing/bank-transfers", json=transfer()).status_code == 403
    assert t.staff.post("/api/billing/bank-transfers", json=transfer()).status_code == 403


def test_new_business_is_free(make_tenant):
    t = make_tenant()
    sub = t.owner.get("/api/billing/subscription").json()
    minutes = sub.pop("minutes")
    assert sub == {"plan": "FREE", "status": "NONE", "cancelAtPeriodEnd": False, "hasBillingAccount": False, "autoRenew": False}
    assert minutes == {"plan": "FREE", "included": 0, "used": 0, "planLeft": 0, "extraLeft": 0, "remaining": 0, "messageOnly": True}


def test_bank_details_show_amount_and_business_reference(make_tenant):
    t = make_tenant()
    d = t.owner.get("/api/billing/bank-details").json()
    assert "amount" not in d and d["currency"] == "PKR" and d["accountTitle"] == "VoxDesk AI"
    assert d["reference"] == f"VDX-{t.business_id.hex[:8].upper()}"


def test_bank_transfer_off_when_not_configured(make_tenant, monkeypatch):
    import dataclasses

    from app.core import config

    t = make_tenant()
    off = dataclasses.replace(config.get_settings(), bank_account_title="")
    monkeypatch.setattr(bank_transfer, "get_settings", lambda: off)
    assert t.owner.get("/api/billing/bank-details").status_code == 503
    assert t.owner.post("/api/billing/bank-transfers", json=transfer()).status_code == 503


def test_card_checkout_unavailable_until_safepay_is_set_up(make_tenant):
    t = make_tenant()
    for method in ("SAFEPAY_CARD", "SAFEPAY_RECURRING"):
        r = t.owner.post("/api/billing/checkout-session", json={"plan": "PRO", "method": method, "return_path": "/owner/settings"})
        assert r.status_code == 503
    r = t.owner.post("/api/billing/checkout-session", json={"plan": "PRO", "method": "BANK_TRANSFER"})
    assert r.status_code == 422


# --- Bank transfer lifecycle ---------------------------------------------------------


def test_submission_alone_never_grants_pro(make_tenant, db):
    t = make_tenant()
    p = submit(t)
    assert p["status"] == "PENDING_REVIEW" and p["amount"] == 10999 and p["purpose"] == "PLAN" and p["plan"] == "PRO" and p["method"] == "BANK_TRANSFER"
    sub = t.owner.get("/api/billing/subscription").json()
    assert sub["plan"] == "FREE" and sub["pendingPayment"]["id"] == p["id"]
    assert effective_plan(db, t.business_id) == Plan.FREE
    assert t.owner.post("/api/services", json=SERVICE).status_code == 402


def test_approval_grants_one_month(make_tenant, db):
    t = make_tenant()
    p = submit(t)
    before = datetime.now(UTC)
    end = approve(db, p["id"])
    assert add_months(before) <= end <= add_months(datetime.now(UTC))

    sub = t.owner.get("/api/billing/subscription").json()
    assert sub["plan"] == "PRO" and sub["status"] == "ACTIVE" and sub["method"] == "BANK_TRANSFER"
    assert sub["priceLabel"] == "Rs 10,999 / month" and sub["cancelAtPeriodEnd"] is True and "pendingPayment" not in sub
    assert t.owner.get("/api/auth/session").json()["business"]["plan"] == "PRO"
    assert t.owner.post("/api/services", json=SERVICE).status_code == 201

    history = t.owner.get("/api/billing/payments").json()
    assert history[0]["status"] == "SUCCEEDED" and history[0]["periodEnd"]
    assert audit_actions(db, t.business_id) == ["bank_transfer_submitted", "plan_extended", "bank_transfer_approved"]
    assert owner_notifications(db, t.business_id) == ["Bank transfer confirmed"]


def test_payment_cannot_be_approved_twice(make_tenant, db):
    t = make_tenant()
    p = submit(t)
    approve(db, p["id"])
    with pytest.raises(BillingError):
        approve(db, p["id"])
    with pytest.raises(BillingError):
        bank_transfer.reject(db, uuid.UUID(p["id"]), "Test Admin", "late")


def test_rejection_keeps_plan_and_tells_owner_why(make_tenant, db):
    t = make_tenant()
    p = submit(t, ref="REJ-001")
    bank_transfer.reject(db, uuid.UUID(p["id"]), "Test Admin", "No matching credit on the statement")
    assert effective_plan(db, t.business_id) == Plan.FREE
    history = t.owner.get("/api/billing/payments").json()
    assert history[0]["status"] == "REJECTED" and history[0]["reason"] == "No matching credit on the statement"
    assert owner_notifications(db, t.business_id) == ["Bank transfer not confirmed"]
    with pytest.raises(BillingError):
        bank_transfer.reject(db, uuid.UUID(p["id"]), "Test Admin", "   ")
    # After a rejection the same reference may be submitted again (e.g. a corrected claim).
    assert t.owner.post("/api/billing/bank-transfers", json=transfer(ref="REJ-001")).status_code == 201


def test_reject_requires_a_reason(make_tenant, db):
    t = make_tenant()
    p = submit(t)
    with pytest.raises(BillingError):
        bank_transfer.reject(db, uuid.UUID(p["id"]), "Test Admin", "  ")


def test_one_open_transfer_per_business(make_tenant):
    t = make_tenant()
    submit(t)
    r = t.owner.post("/api/billing/bank-transfers", json=transfer())
    assert r.status_code == 409 and "already waiting" in r.json()["message"]


def test_reference_cannot_be_reused_even_by_another_business(make_tenant):
    a, b = make_tenant(), make_tenant()
    submit(a, ref="hbl 778 899")  # stored normalised
    r = b.owner.post("/api/billing/bank-transfers", json=transfer(ref="HBL778899"))
    assert r.status_code == 409 and "already been submitted" in r.json()["message"]


@pytest.mark.parametrize("body_patch,field", [
    ({"paidOn": (date.today() + timedelta(days=2)).isoformat()}, "paidOn"),
    ({"paidOn": (date.today() - timedelta(days=90)).isoformat()}, "paidOn"),
    ({"transactionReference": "x!"}, "transactionReference"),
    ({"payerName": "  "}, "payerName"),
])
def test_invalid_transfer_rejected(make_tenant, body_patch, field):
    t = make_tenant()
    r = t.owner.post("/api/billing/bank-transfers", json=transfer() | body_patch)
    assert r.status_code == 422 and field in r.json()["fields"], r.text


def test_client_cannot_set_the_amount(make_tenant):
    t = make_tenant()
    r = t.owner.post("/api/billing/bank-transfers", json=transfer() | {"amount": 1, "amountPaisa": 1})
    assert r.status_code == 201 and r.json()["amount"] == 10999


# --- Periods -------------------------------------------------------------------------


def test_paying_early_stacks_onto_the_current_period(make_tenant, db):
    t = make_tenant()
    first_end = approve(db, submit(t)["id"])
    second_end = approve(db, submit(t)["id"])
    assert second_end == add_months(first_end)


def test_concurrent_grants_both_count(make_tenant, db):
    """Two payments confirmed at the same moment must add two months, not one."""
    from app.db import new_session

    t = make_tenant()
    ids = []
    for _ in range(2):
        p = Payment(business_id=t.business_id, method=PaymentMethod.SAFEPAY_CARD, status=PaymentStatus.CREATED,
                    amount_paisa=1099900, plan=Plan.PRO, provider_ref=f"track_{uuid.uuid4().hex}")
        db.add(p)
        db.flush()
        ids.append(p.id)
    db.commit()

    # Timeouts everywhere: if one thread fails, the test fails instead of hanging.
    barrier = threading.Barrier(2, timeout=10)
    errors: list[BaseException] = []

    def confirm(payment_id):
        try:
            with new_session() as s:
                s.execute(text("SET lock_timeout = '10s'"))
                payment = s.get(Payment, payment_id)
                barrier.wait()
                grant_month(s, payment, actor="SYSTEM")
                s.commit()
        except BaseException as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=confirm, args=(i,), daemon=True) for i in ids]
    start = datetime.now(UTC)
    [th.start() for th in threads]
    [th.join(timeout=30) for th in threads]
    assert not any(th.is_alive() for th in threads), "a grant thread did not finish"
    assert not errors, errors
    end = subscription(db, t.business_id).current_period_end
    assert end >= add_months(add_months(start)) - timedelta(seconds=5)


def test_grace_then_expiry(make_tenant, db):
    t = make_tenant()
    approve(db, submit(t)["id"])
    now = datetime.now(UTC)

    set_period_end(db, t.business_id, now - timedelta(days=1))  # inside 3-day grace
    sub = t.owner.get("/api/billing/subscription").json()
    assert sub["plan"] == "PRO" and sub["status"] == "PAST_DUE"
    assert t.owner.post("/api/services", json=SERVICE).status_code == 201

    set_period_end(db, t.business_id, now - timedelta(days=4))  # grace over, before any job ran
    sub = t.owner.get("/api/billing/subscription").json()
    assert sub["plan"] == "FREE" and sub["status"] == "CANCELED"
    assert t.owner.get("/api/auth/session").json()["business"]["plan"] == "FREE"
    assert t.owner.post("/api/services", json=SERVICE).status_code == 402


def test_renewing_after_lapse_starts_from_now(make_tenant, db):
    t = make_tenant()
    approve(db, submit(t)["id"])
    set_period_end(db, t.business_id, datetime.now(UTC) - timedelta(days=10))
    before = datetime.now(UTC)
    end = approve(db, submit(t)["id"])
    assert end >= add_months(before)


# --- Daily job -----------------------------------------------------------------------


def test_daily_job_reminds_once_expires_once_and_closes_checkouts(make_tenant, db):
    from app.services.payments.daily import run_daily

    due, lapsed = make_tenant(), make_tenant()
    approve(db, submit(due)["id"])
    approve(db, submit(lapsed)["id"])
    now = datetime.now(UTC)
    set_period_end(db, due.business_id, now + timedelta(days=3))
    set_period_end(db, lapsed.business_id, now - timedelta(days=5))
    stale = Payment(business_id=due.business_id, method=PaymentMethod.SAFEPAY_CARD, status=PaymentStatus.CREATED,
                    amount_paisa=1099900, plan=Plan.PRO, provider_ref=f"track_{uuid.uuid4().hex}", created_at=now - timedelta(days=2))
    db.add(stale)
    db.commit()

    first = run_daily(db)
    assert first.reminders >= 1 and first.expired >= 1 and first.abandoned_checkouts >= 1
    assert "Plan renewal due" in owner_notifications(db, due.business_id)
    row = subscription(db, lapsed.business_id)
    assert row.plan == Plan.FREE and row.status == SubscriptionStatus.CANCELED
    assert "Pro plan ended" in owner_notifications(db, lapsed.business_id)
    assert "plan_expired" in audit_actions(db, lapsed.business_id)
    db.expire_all()
    assert db.get(Payment, stale.id).status == PaymentStatus.EXPIRED

    second = run_daily(db)
    assert owner_notifications(db, due.business_id).count("Plan renewal due") == 1
    assert owner_notifications(db, lapsed.business_id).count("Pro plan ended") == 1
    assert second.expired == 0


# --- Tenant isolation ----------------------------------------------------------------


def test_owners_only_see_their_own_payments(make_tenant, db):
    a, b = make_tenant(), make_tenant()
    pa = submit(a)
    assert [p["id"] for p in a.owner.get("/api/billing/payments").json()] == [pa["id"]]
    assert b.owner.get("/api/billing/payments").json() == []
    assert "pendingPayment" not in b.owner.get("/api/billing/subscription").json()
    approve(db, pa["id"])
    assert effective_plan(db, b.business_id) == Plan.FREE


# --- Admin CLI -----------------------------------------------------------------------


def test_cli_approve_and_reject(make_tenant, db, capsys):
    from app import cli

    t = make_tenant()
    p = submit(t)
    assert cli.main(["payments", "pending"]) == 0
    assert p["id"] in capsys.readouterr().out

    # Without a terminal the CLI won't approve unless --yes confirms the statement was checked.
    assert cli.main(["payments", "approve", p["id"], "--admin", "Hadia"]) == 1
    assert effective_plan(db, t.business_id) == Plan.FREE

    assert cli.main(["payments", "approve", p["id"], "--admin", "Hadia", "--yes"]) == 0
    assert effective_plan(db, t.business_id) == Plan.PRO
    assert cli.main(["payments", "approve", p["id"], "--admin", "Hadia", "--yes"]) == 1  # already applied

    q = submit(t)
    assert cli.main(["payments", "reject", q["id"], "--admin", "Hadia", "--reason", "Not on statement", "--yes"]) == 0
    db.expire_all()
    assert db.get(Payment, uuid.UUID(q["id"])).reviewed_by == "Hadia"
    assert cli.main(["payments", "show", q["id"]]) == 0
    assert "Not on statement" in capsys.readouterr().out
