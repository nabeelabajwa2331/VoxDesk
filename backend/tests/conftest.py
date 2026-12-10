"""Test setup: a separate PostgreSQL database, migrated with Alembic and emptied per test session.

The database comes from TEST_DATABASE_URL, or DATABASE_URL with the name changed to
<name>_test. Tests refuse to run against a database whose name doesn't end in "_test",
so they can never touch development data.
"""

import os
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import app.core.config  # noqa: E402,F401  loads backend/.env

_url = make_url(os.environ.get("TEST_DATABASE_URL") or os.environ["DATABASE_URL"])
if not (_url.database or "").endswith("_test"):
    _url = _url.set(database=f"{_url.database}_test")
if not _url.database.endswith("_test"):
    raise RuntimeError("Refusing to run tests against a database not named *_test.")
TEST_URL = _url.render_as_string(hide_password=False)

# Before any app module reads settings or opens the engine (both are cached).
os.environ["DATABASE_URL"] = TEST_URL
os.environ.update(
    APP_ENV="test",
    COOKIE_SECURE="false",  # the test client talks plain http://testserver
    BANK_ACCOUNT_TITLE="VoxDesk AI",
    BANK_NAME="Test Bank",
    BANK_IBAN="PK00TEST0000000000000000",
    BANK_ACCOUNT_NUMBER="",
    PRO_AMOUNT_PAISA="1099900",
    BILLING_GRACE_DAYS="3",
    RENEWAL_REMINDER_DAYS="5",
)
# Tests never use real service keys from backend/.env (no network calls, no charges).
for key in (
    "SAFEPAY_API_KEY", "SAFEPAY_SECRET_KEY", "SAFEPAY_WEBHOOK_SECRET", "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "STRIPE_PRICE_PRO",
    "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "DEEPGRAM_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "AZURE_SPEECH_KEY", "ELEVEN_API_KEY",
    "SMTP_USER", "SMTP_PASSWORD",
):
    os.environ[key] = ""
os.environ["MAIL_BACKEND"] = "console"

import uuid  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import UTC, datetime  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

PASSWORD = "test-password-1"


def _create_database() -> None:
    admin = create_engine(_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": _url.database}):
            conn.execute(text(f'CREATE DATABASE "{_url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database():
    _create_database()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")
    from app.db.session import get_engine

    with get_engine().begin() as conn:  # start from empty tables (test database only)
        tables = conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")).all()
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    yield


@pytest.fixture(autouse=True)
def outbox():
    """Capture emails instead of sending them, and start each test with fresh rate limits."""
    from app.core import mailer, ratelimit

    mailer.outbox = []
    ratelimit.reset()
    yield mailer.outbox
    mailer.outbox = None


@pytest.fixture()
def db():
    from app.db import new_session

    with new_session() as session:
        yield session


@dataclass
class Tenant:
    business_id: uuid.UUID
    owner: TestClient
    receptionist: TestClient
    staff: TestClient
    owner_email: str
    staff_id: uuid.UUID


def _login(email: str) -> TestClient:
    from app.main import app

    client = TestClient(app)
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture()
def make_tenant(db):
    """A business with an owner, a receptionist and a staff login, each signed in."""
    from app.core.security import hash_password
    from app.db.enums import UserRole
    from app.models import Business, BusinessMembership, Staff, User

    password_hash = hash_password(PASSWORD)

    def make() -> Tenant:
        tag = uuid.uuid4().hex[:10]
        business = Business(name=f"Salon {tag}", time_zone="Asia/Karachi", currency="PKR")
        db.add(business)
        db.flush()
        staff = Staff(business_id=business.id, name="Stylist", title="Stylist", phone="+923001112233")
        db.add(staff)
        db.flush()
        emails = {role: f"{role.value.lower()}-{tag}@example.com" for role in UserRole}
        for role, email in emails.items():
            user = User(email=email, name=role.value.title(), password_hash=password_hash, email_verified_at=datetime.now(UTC))
            db.add(user)
            db.flush()
            db.add(BusinessMembership(business_id=business.id, user_id=user.id, role=role,
                                      staff_id=staff.id if role == UserRole.STAFF else None))
        db.commit()
        return Tenant(
            business_id=business.id,
            owner=_login(emails[UserRole.OWNER]),
            receptionist=_login(emails[UserRole.RECEPTIONIST]),
            staff=_login(emails[UserRole.STAFF]),
            owner_email=emails[UserRole.OWNER],
            staff_id=staff.id,
        )

    return make
