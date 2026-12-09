"""Forgot password: emailed single-use link, sign-out everywhere, no account probing."""

import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import EmailToken, User
from tests.conftest import PASSWORD

NEW_PASSWORD = "brand-new-pass-1"


def reset_token(mail) -> str:
    return re.search(r"/reset-password/(\S+)", mail.text).group(1)


def request(email: str):
    return TestClient(app).post("/api/auth/forgot-password", json={"email": email})


def login(email: str, password: str) -> int:
    return TestClient(app).post("/api/auth/login", json={"email": email, "password": password}).status_code


def test_reset_flow_signs_out_everywhere_and_signs_in_here(make_tenant, outbox):
    t = make_tenant()
    assert t.owner.get("/api/auth/session").status_code == 200
    r = request(t.owner_email.upper())
    assert r.status_code == 202 and "Check your email" in r.json()["message"]
    assert len(outbox) == 1 and outbox[0].to == t.owner_email and "Reset" in outbox[0].subject

    c = TestClient(app)
    r = c.post("/api/auth/reset-password", json={"token": reset_token(outbox[0]), "password": NEW_PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "OWNER"
    assert c.get("/api/auth/session").status_code == 200  # signed in here
    assert t.owner.get("/api/auth/session").status_code == 401  # old session ended
    assert login(t.owner_email, PASSWORD) == 401
    assert login(t.owner_email, NEW_PASSWORD) == 200


def test_link_works_once(make_tenant, outbox):
    t = make_tenant()
    request(t.owner_email)
    token = reset_token(outbox[0])
    assert TestClient(app).post("/api/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 200
    r = TestClient(app).post("/api/auth/reset-password", json={"token": token, "password": "another-pass-9"})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_LINK"
    assert login(t.owner_email, NEW_PASSWORD) == 200


def test_new_request_replaces_old_link(make_tenant, outbox):
    t = make_tenant()
    request(t.owner_email)
    request(t.owner_email)
    first, second = reset_token(outbox[0]), reset_token(outbox[1])
    assert TestClient(app).post("/api/auth/reset-password", json={"token": first, "password": NEW_PASSWORD}).status_code == 400
    assert TestClient(app).post("/api/auth/reset-password", json={"token": second, "password": NEW_PASSWORD}).status_code == 200


def test_expired_link_fails(make_tenant, outbox, db):
    t = make_tenant()
    request(t.owner_email)
    row = db.scalars(select(EmailToken).join(User, User.id == EmailToken.user_id).where(User.email == t.owner_email)).one()
    row.created_at = datetime.now(UTC) - timedelta(hours=2)
    row.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert TestClient(app).post("/api/auth/reset-password", json={"token": reset_token(outbox[0]), "password": NEW_PASSWORD}).status_code == 400
    assert login(t.owner_email, PASSWORD) == 200  # unchanged


def test_unknown_email_same_answer_no_email(outbox):
    r = request("nobody-here@example.com")
    assert r.status_code == 202 and "Check your email" in r.json()["message"]
    assert request("not-an-email").status_code == 202
    assert outbox == []


def test_short_password_rejected(make_tenant, outbox):
    t = make_tenant()
    request(t.owner_email)
    r = TestClient(app).post("/api/auth/reset-password", json={"token": reset_token(outbox[0]), "password": "short"})
    assert r.status_code == 422 and "password" in r.json()["fields"]
    assert login(t.owner_email, PASSWORD) == 200


def test_unconfirmed_owner_becomes_confirmed(outbox, db):
    email = "reset-unconfirmed@example.com"
    TestClient(app).post("/api/auth/signup", json={"businessName": "Reset Salon", "name": "R", "email": email, "password": PASSWORD})
    assert login(email, PASSWORD) == 403
    request(email)
    reset_mail = next(m for m in outbox if "Reset" in m.subject)
    assert TestClient(app).post("/api/auth/reset-password", json={"token": reset_token(reset_mail), "password": NEW_PASSWORD}).status_code == 200
    assert login(email, NEW_PASSWORD) == 200


def test_requests_are_rate_limited(make_tenant):
    t = make_tenant()
    codes = [request(t.owner_email).status_code for _ in range(4)]
    assert codes == [202, 202, 202, 429]
