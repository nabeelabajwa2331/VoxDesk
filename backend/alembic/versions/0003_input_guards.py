"""input guards: no blank names, trimmed service names, no NaN prices, real time zones, staff offer the service

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-25

Existing rows are checked, not changed. If a row breaks a rule (e.g. both "Cut" and "cut "
exist) the upgrade stops and rolls back, so nothing is renamed or merged silently.
Triggers do not re-check rows that already exist.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAMED_TABLES = ("businesses", "customers", "services", "staff")
PRICED_TABLES = ("appointments", "services")


def upgrade() -> None:
    # 1. Names must contain something other than whitespace.
    for table in NAMED_TABLES:
        op.create_check_constraint(op.f(f"ck_{table}_name_not_blank"), table, r"name ~ '\S'")

    # 2. "Cut" and "cut " are the same service.
    op.drop_index("uq_services_business_id_lower_name", table_name="services")
    op.create_index(
        "uq_services_business_id_lower_name", "services", ["business_id", sa.literal_column("lower(btrim(name))")], unique=True
    )

    # 3. NUMERIC accepts 'NaN', and PostgreSQL sorts NaN above every number, so `>= 0` let it in.
    for table in PRICED_TABLES:
        op.drop_constraint(op.f(f"ck_{table}_price_nonneg"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_price_nonneg"), table, "price >= 0 AND price <> 'NaN'")

    # 4. Time zones must be real IANA Area/Location names (or UTC). AT TIME ZONE also accepts
    #    abbreviations ("PKT") and POSIX rules ("ABC5"), which browsers reject, so the pattern
    #    rules those out first. (Looking in pg_timezone_names takes over half a second.)
    op.execute(
        r"""
        CREATE FUNCTION check_business_time_zone() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            known boolean := NEW.time_zone = 'UTC'
                OR NEW.time_zone ~ '^Etc/GMT[+-][0-9]{1,2}$'
                OR (NEW.time_zone ~ '^[A-Za-z_]+(/[A-Za-z_-]+)+$' AND NEW.time_zone !~ '^(posix|right)/');
        BEGIN
            IF known THEN
                BEGIN
                    PERFORM now() AT TIME ZONE NEW.time_zone;
                EXCEPTION WHEN invalid_parameter_value THEN
                    known := false;
                END;
            END IF;
            IF known IS NOT TRUE THEN
                RAISE EXCEPTION 'unknown time zone: %', NEW.time_zone
                    USING ERRCODE = 'check_violation', CONSTRAINT = 'ck_businesses_time_zone_known';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_businesses_time_zone_insert BEFORE INSERT ON businesses "
        "FOR EACH ROW EXECUTE FUNCTION check_business_time_zone()"
    )
    op.execute(
        "CREATE TRIGGER trg_businesses_time_zone_update BEFORE UPDATE OF time_zone ON businesses "
        "FOR EACH ROW WHEN (NEW.time_zone IS DISTINCT FROM OLD.time_zone) EXECUTE FUNCTION check_business_time_zone()"
    )

    # 5. Staff can only be booked for services they offer *at booking time*. Not a foreign key:
    #    that would stop a staff member dropping a service they have past appointments for.
    #    FOR KEY SHARE makes a concurrent removal of the link wait for this booking.
    #    AFTER, so the overlap rule and the foreign keys (cross-tenant ids -> NOT_FOUND) are
    #    reported first; foreign key triggers are named "RI_..." and fire before "trg_...".
    op.execute(
        """
        CREATE FUNCTION check_appointment_staff_service() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM staff_services
             WHERE staff_id = NEW.staff_id AND service_id = NEW.service_id AND business_id = NEW.business_id
               FOR KEY SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'staff member % does not offer service %', NEW.staff_id, NEW.service_id
                    USING ERRCODE = 'check_violation', CONSTRAINT = 'ck_appointments_staff_offers_service';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_appointments_staff_service_insert AFTER INSERT ON appointments "
        "FOR EACH ROW EXECUTE FUNCTION check_appointment_staff_service()"
    )
    op.execute(
        "CREATE TRIGGER trg_appointments_staff_service_update AFTER UPDATE OF staff_id, service_id ON appointments "
        "FOR EACH ROW WHEN (NEW.staff_id IS DISTINCT FROM OLD.staff_id OR NEW.service_id IS DISTINCT FROM OLD.service_id) "
        "EXECUTE FUNCTION check_appointment_staff_service()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_appointments_staff_service_update ON appointments")
    op.execute("DROP TRIGGER trg_appointments_staff_service_insert ON appointments")
    op.execute("DROP FUNCTION check_appointment_staff_service()")
    op.execute("DROP TRIGGER trg_businesses_time_zone_update ON businesses")
    op.execute("DROP TRIGGER trg_businesses_time_zone_insert ON businesses")
    op.execute("DROP FUNCTION check_business_time_zone()")

    for table in PRICED_TABLES:
        op.drop_constraint(op.f(f"ck_{table}_price_nonneg"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_price_nonneg"), table, "price >= 0")

    op.drop_index("uq_services_business_id_lower_name", table_name="services")
    op.create_index(
        "uq_services_business_id_lower_name", "services", ["business_id", sa.literal_column("lower(name)")], unique=True
    )

    for table in NAMED_TABLES:
        op.drop_constraint(op.f(f"ck_{table}_name_not_blank"), table, type_="check")
