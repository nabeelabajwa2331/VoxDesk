import os
import re

import pytest
from sqlalchemy import create_engine, create_mock_engine, text

import app.models  # noqa: F401  registers every table
from app.db.base import Base


@pytest.fixture(scope="session")
def schema_names() -> set[str]:
    """Every constraint/index name the models produce, read from the compiled DDL."""
    statements: list[str] = []

    def collect(sql, *_args, **_kwargs):
        statements.append(str(sql.compile(dialect=engine.dialect)))

    engine = create_mock_engine("postgresql+psycopg://", collect)
    Base.metadata.create_all(engine, checkfirst=False)
    return set(re.findall(r"\b((?:pk|uq|fk|ck|ix|ex)_[a-z0-9_]+)", " ".join(statements)))


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a database migrated with `alembic upgrade head`")
    eng = create_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """A connection whose work is rolled back after each test."""
    with engine.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()


@pytest.fixture
def tenant(db):
    """One business with a staff member, a 45-minute service and a customer."""
    row = db.execute(
        text(
            """
            WITH b AS (INSERT INTO businesses (name) VALUES ('Test Salon') RETURNING id),
                 st AS (INSERT INTO staff (business_id, name, title, phone)
                        SELECT id, 'Ayesha', 'Stylist', '0300 1112233' FROM b RETURNING id),
                 sv AS (INSERT INTO services (business_id, name, duration_min, price)
                        SELECT id, 'Haircut', 45, 2500 FROM b RETURNING id),
                 cu AS (INSERT INTO customers (business_id, name, phone, phone_e164)
                        SELECT id, 'Hina', '0300 9998877', '+923009998877' FROM b RETURNING id),
                 ss AS (INSERT INTO staff_services (business_id, staff_id, service_id)
                        SELECT b.id, st.id, sv.id FROM b, st, sv)
            SELECT b.id AS business_id, st.id AS staff_id, sv.id AS service_id, cu.id AS customer_id
            FROM b, st, sv, cu
            """
        )
    ).one()
    return row._asdict()
