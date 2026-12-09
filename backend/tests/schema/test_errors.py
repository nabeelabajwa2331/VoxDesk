from types import SimpleNamespace

from app.db.errors import CONSTRAINT_ERRORS, TRIGGER_CONSTRAINTS, api_error_for, api_error_from_db

FRONTEND_CODES = {
    "SLOT_UNAVAILABLE", "CONFLICT", "VALIDATION", "UNAUTHENTICATED", "FORBIDDEN",
    "NOT_FOUND", "PLAN_REQUIRED", "NETWORK", "SERVER",
}


def test_every_mapped_constraint_exists_in_the_schema(schema_names):
    # Catches a renamed constraint silently turning a 409 into a 500.
    assert set(CONSTRAINT_ERRORS) - schema_names == TRIGGER_CONSTRAINTS


def test_codes_are_ones_the_frontend_knows():
    assert {spec.code for spec in CONSTRAINT_ERRORS.values()} <= FRONTEND_CODES


def test_double_booking_is_slot_unavailable():
    spec = api_error_for("23P01", "ex_appointments_staff_no_overlap")
    assert (spec.status, spec.code) == (409, "SLOT_UNAVAILABLE")


def test_unknown_violation_is_left_to_the_caller():
    assert api_error_for("23502", "whatever") is None
    assert api_error_for("23503", "fk_x").code == "NOT_FOUND"


def test_deleting_a_row_in_use_is_a_conflict_not_not_found():
    message = 'update or delete on table "services" violates foreign key constraint "fk_x" on table "appointments"'
    assert api_error_for("23503", "fk_x", message).code == "CONFLICT"
    assert api_error_for("23001", "fk_x").code == "CONFLICT"


def test_bad_values_are_validation_errors():
    for sqlstate in ("22001", "22003"):
        spec = api_error_for(sqlstate, None)
        assert (spec.status, spec.code) == (422, "VALIDATION")


def test_reads_psycopg_diagnostics():
    orig = SimpleNamespace(sqlstate="23505", diag=SimpleNamespace(constraint_name="uq_users_email"))
    spec = api_error_from_db(SimpleNamespace(orig=orig))
    assert spec.body() == {
        "code": "CONFLICT",
        "message": "This email is already used by another account.",
        "fields": {"email": "Already in use."},
    }
