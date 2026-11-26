"""Runs against a real PostgreSQL migrated to head (TEST_DATABASE_URL). Each test rolls back."""

import threading
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.errors import api_error_from_db
from app.db.idempotency import OP_APPOINTMENT_CREATE, ClaimStatus, claim, request_fingerprint

BOOK = text(
    """
    INSERT INTO appointments (business_id, customer_id, staff_id, service_id,
                              starts_at, ends_at, status, source, price)
    VALUES (:business_id, :customer_id, :staff_id, :service_id,
            :starts, :ends, :status, 'RECEPTION', 2500)
    RETURNING id
    """
)


def violation(db, statement, params):
    """Run a statement that must fail; return the ApiErrorSpec it maps to."""
    savepoint = db.begin_nested()
    with pytest.raises(DBAPIError) as caught:
        db.execute(statement, params)
    savepoint.rollback()
    return api_error_from_db(caught.value)


def book(tenant, starts, ends, status="CONFIRMED"):
    return {**tenant, "starts": starts, "ends": ends, "status": status}


def test_overlapping_booking_is_slot_unavailable(db, tenant):
    db.execute(BOOK, book(tenant, "2026-11-24 10:00+05", "2026-11-24 10:45+05"))
    spec = violation(db, BOOK, book(tenant, "2026-11-24 10:30+05", "2026-11-24 11:15+05"))
    assert (spec.status, spec.code) == (409, "SLOT_UNAVAILABLE")


def test_back_to_back_and_cancelled_bookings_are_allowed(db, tenant):
    db.execute(BOOK, book(tenant, "2026-11-24 10:00+05", "2026-11-24 10:45+05"))
    db.execute(BOOK, book(tenant, "2026-11-24 10:45+05", "2026-11-24 11:30+05"))  # '[)' range
    db.execute(
        text("UPDATE appointments SET status = 'CANCELLED', cancelled_at = now() WHERE starts_at = '2026-11-24 10:00+05'")
    )
    db.execute(BOOK, book(tenant, "2026-11-24 10:00+05", "2026-11-24 10:45+05"))  # slot freed


def test_duplicate_customer_phone_points_at_the_phone_field(db, tenant):
    spec = violation(
        db,
        text("INSERT INTO customers (business_id, name, phone, phone_e164) VALUES (:b, 'Other', '0300-999-8877', '+923009998877')"),
        {"b": tenant["business_id"]},
    )
    assert (spec.code, spec.fields) == ("CONFLICT", {"phone": "Already used by another customer."})


def test_service_names_are_unique_ignoring_case_and_spaces(db, tenant):
    spec = violation(
        db,
        text("INSERT INTO services (business_id, name, duration_min, price) VALUES (:b, ' HAIRCUT ', 30, 1)"),
        {"b": tenant["business_id"]},
    )
    assert (spec.code, spec.fields) == ("CONFLICT", {"name": "Already used by another service."})


def test_cross_tenant_reference_is_not_found(db, tenant):
    other = db.execute(text("INSERT INTO businesses (name) VALUES ('Other') RETURNING id")).scalar_one()
    spec = violation(db, BOOK, {**book(tenant, "2026-11-25 10:00+05", "2026-11-25 10:45+05"), "business_id": other})
    assert spec.code == "NOT_FOUND"


def _member(db, tenant, role, staff_id):
    user = db.execute(
        text("INSERT INTO users (email, password_hash, name) VALUES (:e, 'x', 'U') RETURNING id"),
        {"e": f"{role.lower()}@test.pk"},
    ).scalar_one()
    return {"b": tenant["business_id"], "u": user, "r": role, "s": staff_id}


MEMBER = text("INSERT INTO business_memberships (business_id, user_id, role, staff_id) VALUES (:b, :u, :r, :s)")


def test_owner_can_also_be_bookable_staff(db, tenant):
    db.execute(MEMBER, _member(db, tenant, "OWNER", tenant["staff_id"]))


def test_staff_login_must_be_linked_to_a_staff_row(db, tenant):
    savepoint = db.begin_nested()
    with pytest.raises(IntegrityError, match="ck_business_memberships_staff_role_requires_staff_link"):
        db.execute(MEMBER, _member(db, tenant, "STAFF", None))
    savepoint.rollback()


def test_updated_at_moves_on_raw_sql_updates(db, tenant):
    # now() is fixed for a transaction, so compare against clock_timestamp() via a backdated row.
    db.execute(text("UPDATE staff SET updated_at = '2000-01-01' WHERE id = :s"), {"s": tenant["staff_id"]})
    stamp = db.execute(text("SELECT updated_at FROM staff WHERE id = :s"), {"s": tenant["staff_id"]}).scalar_one()
    assert stamp.year > 2000  # the trigger overrode the explicit value


def test_idempotency_key_requires_request_hash(db, tenant):
    savepoint = db.begin_nested()
    with pytest.raises(IntegrityError, match="request_hash"):
        db.execute(
            text("INSERT INTO idempotency_keys (business_id, operation, key, resource_id) VALUES (:b, 'appointment.create', 'k', gen_random_uuid())"),
            {"b": tenant["business_id"]},
        )
    savepoint.rollback()


SERVICE = text("INSERT INTO services (business_id, name, duration_min, price) VALUES (:b, :name, 30, :price)")


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_blank_names_are_rejected(db, tenant, name):
    spec = violation(db, SERVICE, {"b": tenant["business_id"], "name": name, "price": 1})
    assert (spec.code, spec.fields) == ("VALIDATION", {"name": "This field is required."})


@pytest.mark.parametrize("price", ["NaN", "-1", "99999999999"])
def test_bad_prices_are_rejected(db, tenant, price):
    assert violation(db, SERVICE, {"b": tenant["business_id"], "name": "New", "price": price}).code == "VALIDATION"


def test_too_long_names_are_rejected(db, tenant):
    assert violation(db, SERVICE, {"b": tenant["business_id"], "name": "x" * 121, "price": 1}).code == "VALIDATION"


def test_time_zone_must_exist(db, tenant):
    update = text("UPDATE businesses SET time_zone = :tz WHERE id = :b")
    for good in ("Europe/London", "America/Port-au-Prince", "America/Argentina/Buenos_Aires", "Etc/GMT+5", "UTC"):
        db.execute(update, {"tz": good, "b": tenant["business_id"]})
    for bad in ("Mars/Base", "Mars/Base5", "ABC5", "PKT", ""):
        spec = violation(db, update, {"tz": bad, "b": tenant["business_id"]})
        assert spec.fields == {"timeZone": "Unknown time zone."}
    spec = violation(db, text("INSERT INTO businesses (name, time_zone) VALUES ('X', 'Mars/Base')"), {})
    assert spec.fields == {"timeZone": "Unknown time zone."}


def test_staff_must_offer_the_service(db, tenant):
    db.execute(BOOK, book(tenant, "2026-11-24 10:00+05", "2026-11-24 10:45+05"))
    db.execute(text("DELETE FROM staff_services WHERE staff_id = :s"), {"s": tenant["staff_id"]})

    spec = violation(db, BOOK, book(tenant, "2026-11-24 12:00+05", "2026-11-24 12:45+05"))
    assert (spec.status, spec.message) == (422, "That staff member does not offer this service.")

    # Existing appointments can still be updated after the staff member drops the service.
    db.execute(text("UPDATE appointments SET status = 'COMPLETED', staff_id = staff_id WHERE staff_id = :s"), {"s": tenant["staff_id"]})

    # Moving to someone who does not offer it is rejected.
    other = db.execute(
        text("INSERT INTO staff (business_id, name, title, phone) VALUES (:b, 'Bilal', 'Barber', '1') RETURNING id"),
        {"b": tenant["business_id"]},
    ).scalar_one()
    move = text("UPDATE appointments SET staff_id = :o WHERE staff_id = :s")
    assert violation(db, move, {"o": other, "s": tenant["staff_id"]}).code == "VALIDATION"


def test_deleting_a_booked_service_is_a_conflict(db, tenant):
    db.execute(BOOK, book(tenant, "2026-11-24 10:00+05", "2026-11-24 10:45+05"))
    assert violation(db, text("DELETE FROM services WHERE id = :service_id"), tenant).code == "CONFLICT"


def _claim(db, tenant, key, resource_id, body):
    return claim(
        db,
        business_id=tenant["business_id"],
        operation=OP_APPOINTMENT_CREATE,
        key=key,
        resource_id=resource_id,
        request_hash=request_fingerprint(OP_APPOINTMENT_CREATE, body),
    )


def test_idempotency_claim_replay_and_mismatch(db, tenant):
    first, second = uuid.uuid4(), uuid.uuid4()
    assert _claim(db, tenant, "k", first, {"a": 1}).status is ClaimStatus.CLAIMED
    replay = _claim(db, tenant, "k", second, {"a": 1})
    assert (replay.status, replay.resource_id) == (ClaimStatus.REPLAY, first)
    assert _claim(db, tenant, "k", second, {"a": 2}).status is ClaimStatus.MISMATCH


@pytest.mark.parametrize("first_commits", [True, False])
def test_identical_requests_in_parallel(engine, first_commits):
    """The second request waits for the first: it replays on commit and claims on rollback.

    Needs committed rows so two connections can see them; they are deleted at the end.
    """
    with engine.begin() as setup:
        business_id = setup.execute(text("INSERT INTO businesses (name) VALUES ('Race test') RETURNING id")).scalar_one()
    tenant, first_id, second_id, out = {"business_id": business_id}, uuid.uuid4(), uuid.uuid4(), []

    def second_request():
        with engine.begin() as conn:
            out.append(_claim(conn, tenant, "k", second_id, {"a": 1}))

    try:
        with engine.connect() as conn:
            trans = conn.begin()
            assert _claim(conn, tenant, "k", first_id, {"a": 1}).status is ClaimStatus.CLAIMED
            thread = threading.Thread(target=second_request)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive(), "the second request should wait for the first"
            trans.commit() if first_commits else trans.rollback()
            thread.join(timeout=10)
        expected = (ClaimStatus.REPLAY, first_id) if first_commits else (ClaimStatus.CLAIMED, second_id)
        assert [(c.status, c.resource_id) for c in out] == [expected]
    finally:
        with engine.begin() as cleanup:
            cleanup.execute(text("DELETE FROM businesses WHERE id = :b"), {"b": business_id})
