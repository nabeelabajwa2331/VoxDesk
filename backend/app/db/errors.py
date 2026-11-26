"""Translate PostgreSQL constraint violations and bad values into the frontend's ApiError shape.

The frontend (frontend/src/api/errors.ts) understands these codes:
SLOT_UNAVAILABLE, CONFLICT, VALIDATION, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND,
PLAN_REQUIRED, NETWORK, SERVER.

The API layer catches sqlalchemy.exc.DBAPIError (IntegrityError for constraints, DataError for
too-long text and out-of-range numbers), passes it to `api_error_from_db`,
and responds with {"code", "message", "fields"} and the returned status. A None result means
the violation is unexpected (a bug, not a user mistake) and should become a 500.

Messages and field names match what the demo API (frontend/src/mocks/mockApi.ts) returns,
so the UI behaves the same against the mock and the real backend.
"""

from dataclasses import dataclass, field

# PostgreSQL SQLSTATE codes.
UNIQUE_VIOLATION = "23505"
EXCLUSION_VIOLATION = "23P01"
CHECK_VIOLATION = "23514"
FOREIGN_KEY_VIOLATION = "23503"
RESTRICT_VIOLATION = "23001"  # ON DELETE RESTRICT, PostgreSQL 18+
STRING_TOO_LONG = "22001"
NUMERIC_OUT_OF_RANGE = "22003"

FIX_FIELDS = "Please fix the highlighted fields."


@dataclass(frozen=True)
class ApiErrorSpec:
    status: int
    code: str
    message: str
    fields: dict[str, str] = field(default_factory=dict)

    def body(self) -> dict:
        out: dict = {"code": self.code, "message": self.message}
        if self.fields:
            out["fields"] = dict(self.fields)
        return out


def _conflict(message: str, **fields: str) -> ApiErrorSpec:
    return ApiErrorSpec(409, "CONFLICT", message, fields)


def _invalid(**fields: str) -> ApiErrorSpec:
    return ApiErrorSpec(422, "VALIDATION", FIX_FIELDS, fields)


# Raised by triggers in migration 0003, so these names are not in the models' DDL.
TRIGGER_CONSTRAINTS = {"ck_businesses_time_zone_known", "ck_appointments_staff_offers_service"}

IN_USE = _conflict("This is still in use by other records, so it cannot be removed.")
NOT_FOUND = ApiErrorSpec(404, "NOT_FOUND", "That record no longer exists.")

# Keyed by the constraint names that app/db/base.py's naming convention produces.
CONSTRAINT_ERRORS: dict[str, ApiErrorSpec] = {
    # Double booking, whichever channel got there first.
    "ex_appointments_staff_no_overlap": ApiErrorSpec(
        409, "SLOT_UNAVAILABLE", "That time is no longer available. Pick another slot."
    ),
    # Uniqueness the user can fix.
    "uq_customers_business_id_phone_e164": _conflict(
        "A customer with this phone number already exists.", phone="Already used by another customer."
    ),
    "uq_services_business_id_lower_name": _conflict(
        "A service with this name already exists.", name="Already used by another service."
    ),
    "uq_users_email": _conflict("This email is already used by another account.", email="Already in use."),
    "uq_business_memberships_business_id_user_id": _conflict(
        "This person already has access to the business.", email="Already a member."
    ),
    "uq_business_memberships_staff_id": _conflict("This staff member is already linked to a login."),
    "uq_cancellation_requests_open_appointment_id": _conflict(
        "A cancellation request is already open for this appointment."
    ),
    "uq_staff_invitations_live_staff_id": _conflict("An invitation is already pending for this staff member."),
    "uq_business_integrations_business_id_provider": _conflict("This integration is already set up."),
    # CHECK constraints that mirror form fields.
    "ck_customers_phone_e164_format": _invalid(phone="Enter a full phone number."),
    "ck_businesses_name_not_blank": _invalid(name="This field is required."),
    "ck_customers_name_not_blank": _invalid(name="This field is required."),
    "ck_services_name_not_blank": _invalid(name="This field is required."),
    "ck_staff_name_not_blank": _invalid(name="This field is required."),
    "ck_businesses_time_zone_known": _invalid(timeZone="Unknown time zone."),
    "ck_appointments_staff_offers_service": ApiErrorSpec(
        422, "VALIDATION", "That staff member does not offer this service."
    ),
    "ck_services_duration_range": _invalid(durationMin="Enter a duration between 1 minute and 24 hours."),
    "ck_services_price_nonneg": _invalid(price="Price cannot be negative."),
    "ck_appointments_price_nonneg": _invalid(price="Price cannot be negative."),
    "ck_appointments_ends_after_starts": _invalid(start="The appointment must end after it starts."),
    "ck_business_hours_closes_after_opens": _invalid(workingHours="Closing time must be after opening time."),
    "ck_staff_working_hours_closes_after_opens": _invalid(workingHours="Closing time must be after opening time."),
    "ck_staff_breaks_ends_after_starts": _invalid(breaks="A break must end after it starts."),
    "ck_staff_time_off_ends_after_starts": _invalid(unavailable="Time off must end after it starts."),
    "ck_businesses_cancel_notice_hours_nonneg": _invalid(noticeHours="Notice cannot be negative."),
    "ck_businesses_currency_iso": _invalid(currency="Use a 3-letter currency code, e.g. PKR."),
    "ck_receptionist_configs_languages_not_empty": ApiErrorSpec(
        422, "VALIDATION", "Choose at least one language.", {"languages": "Choose at least one language."}
    ),
    "ck_receptionist_configs_min_notice_hours_nonneg": _invalid(minNoticeHours="Notice cannot be negative."),
    "ck_receptionist_configs_max_days_ahead_positive": _invalid(maxDaysAhead="Allow at least 1 day ahead."),
}


def api_error_for(sqlstate: str | None, constraint: str | None, message: str = "") -> ApiErrorSpec | None:
    """Map one error to an ApiErrorSpec, or None if it should be treated as a server error.

    `message` is PostgreSQL's primary message. It is only used to tell the two kinds of foreign
    key violation apart; a translated message falls back to NOT_FOUND.
    """
    if constraint and constraint in CONSTRAINT_ERRORS:
        return CONSTRAINT_ERRORS[constraint]
    if sqlstate == EXCLUSION_VIOLATION:
        # Any future exclusion constraint is also an "already taken" situation.
        return ApiErrorSpec(409, "CONFLICT", "This conflicts with an existing record.")
    if sqlstate == RESTRICT_VIOLATION or (
        sqlstate == FOREIGN_KEY_VIOLATION and message.startswith("update or delete on table")
    ):
        # Deleting a row that others point to, e.g. a service with bookings.
        return IN_USE
    if sqlstate == FOREIGN_KEY_VIOLATION:
        # A referenced row is missing or belongs to another business. Never reveal which.
        return NOT_FOUND
    # PostgreSQL does not say which column these were, so the API layer should also validate
    # lengths and ranges itself. This keeps a missed one from becoming a 500.
    if sqlstate == STRING_TOO_LONG:
        return ApiErrorSpec(422, "VALIDATION", "One of the fields is too long. Shorten it and try again.")
    if sqlstate == NUMERIC_OUT_OF_RANGE:
        return ApiErrorSpec(422, "VALIDATION", "One of the numbers is too large.")
    return None


def api_error_from_db(exc: Exception) -> ApiErrorSpec | None:
    """Accepts sqlalchemy.exc.DBAPIError (or the raw psycopg error)."""
    orig = getattr(exc, "orig", exc)
    diag = getattr(orig, "diag", None)
    return api_error_for(
        getattr(orig, "sqlstate", None),
        getattr(diag, "constraint_name", None),
        getattr(diag, "message_primary", None) or "",
    )
