"""Owner sign-up from the website, email confirmation, and login rules."""

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.enums import UserRole
from app.main import app
from app.models import Business, BusinessMembership, EmailToken, User

PASSWORD = "salon-pass-1"


def signup_body(email: str, **kw) -> dict:
    return {"businessName": "Glow Studio", "name": "Ayesha Khan", "email": email, "phone": "0300 1234567", "password": PASSWORD} | kw


def new_email() -> str:
    return f"owner-{uuid.uuid4().hex[:10]}@example.com"


def link_token(mail, kind: str) -> str:
    m = re.search(rf"/{kind}/(\S+)", mail.text)
    assert m, mail.text
    return m.group(1)


def test_signup_needs_confirmation_before_login(outbox, db):
    c, email = TestClient(app), new_email()
    r = c.post("/api/auth/signup", json=signup_body(email.upper()))
    assert r.status_code == 202 and "Check your email" in r.json()["message"]

    assert len(outbox) == 1 and outbox[0].to == email and "Confirm" in outbox[0].subject
    user = db.scalars(select(User).where(User.email == email)).one()
    assert user.email_verified_at is None and user.password_hash.startswith("$argon2id$")
    member = db.scalars(select(BusinessMembership).where(BusinessMembership.user_id == user.id)).one()
    assert member.role == UserRole.OWNER
    business = db.get(Business, member.business_id)
    assert business.name == "Glow Studio" and business.currency == "PKR" and business.time_zone == "Asia/Karachi"

    r = c.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "EMAIL_NOT_VERIFIED"
    # A wrong password still gets the generic answer (no hint the account exists).
    r = c.post("/api/auth/login", json={"email": email, "password": "wrong-password"})
    assert r.status_code == 401

    r = c.post("/api/auth/verify-email", json={"token": link_token(outbox[0], "verify-email")})
    assert r.status_code == 200 and r.json()["user"]["role"] == "OWNER" and r.json()["business"]["plan"] == "FREE"
    assert c.get("/api/auth/session").status_code == 200  # signed in by the link
    assert TestClient(app).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_confirmation_link_works_once(outbox):
    c, email = TestClient(app), new_email()
    c.post("/api/auth/signup", json=signup_body(email))
    token = link_token(outbox[0], "verify-email")
    assert c.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    r = TestClient(app).post("/api/auth/verify-email", json={"token": token})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_LINK"


def test_expired_confirmation_link_fails(outbox, db):
    c, email = TestClient(app), new_email()
    c.post("/api/auth/signup", json=signup_body(email))
    token = link_token(outbox[0], "verify-email")
    row = db.scalars(select(EmailToken).join(User, User.id == EmailToken.user_id).where(User.email == email)).one()
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert c.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_resend_replaces_the_old_link(outbox):
    c, email = TestClient(app), new_email()
    c.post("/api/auth/signup", json=signup_body(email))
    first = link_token(outbox[0], "verify-email")
    assert c.post("/api/auth/resend-verification", json={"email": email}).status_code == 202
    second = link_token(outbox[1], "verify-email")
    assert first != second
    assert c.post("/api/auth/verify-email", json={"token": first}).status_code == 400
    assert c.post("/api/auth/verify-email", json={"token": second}).status_code == 200


def test_registered_email_gets_same_answer_and_no_second_salon(outbox, db, make_tenant):
    t = make_tenant()
    before = db.scalar(select(func.count()).select_from(Business))
    r = TestClient(app).post("/api/auth/signup", json=signup_body(t.owner_email, businessName="Copycat"))
    assert r.status_code == 202 and "Check your email" in r.json()["message"]
    assert db.scalar(select(func.count()).select_from(Business)) == before
    assert len(outbox) == 1 and outbox[0].to == t.owner_email and "already have" in outbox[0].subject
    # Resend for a confirmed account answers the same and sends nothing.
    assert TestClient(app).post("/api/auth/resend-verification", json={"email": t.owner_email}).status_code == 202
    assert TestClient(app).post("/api/auth/resend-verification", json={"email": "nobody@example.com"}).status_code == 202
    assert len(outbox) == 1


def test_signing_up_again_before_confirming_resends_the_link(outbox, db):
    email = new_email()
    TestClient(app).post("/api/auth/signup", json=signup_body(email))
    TestClient(app).post("/api/auth/signup", json=signup_body(email, businessName="Second try"))
    assert db.scalar(select(func.count()).select_from(User).where(User.email == email)) == 1
    assert "Confirm" in outbox[1].subject


def test_signup_validation(outbox):
    c = TestClient(app)
    assert c.post("/api/auth/signup", json=signup_body(new_email(), password="short")).json()["fields"] == {"password": "Use at least 8 characters."}
    assert "email" in c.post("/api/auth/signup", json=signup_body("not-an-email")).json()["fields"]
    assert "businessName" in c.post("/api/auth/signup", json=signup_body(new_email(), businessName="  ")).json()["fields"]
    assert outbox == []


def test_signup_and_login_are_rate_limited():
    c = TestClient(app)
    codes = [c.post("/api/auth/signup", json=signup_body(new_email())).status_code for _ in range(6)]
    assert codes[:5] == [202] * 5 and codes[5] == 429
    codes = [c.post("/api/auth/login", json={"email": "x@example.com", "password": "nope-nope"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_cli_created_owner_can_sign_in(db):
    from app import cli

    email = new_email()
    import io
    import sys

    stdin, sys.stdin = sys.stdin, io.StringIO(PASSWORD + "\n")
    try:
        assert cli.main(["create-owner", "--business", "CLI Salon", "--name", "Admin Made", "--email", email, "--password-stdin"]) == 0
    finally:
        sys.stdin = stdin
    assert TestClient(app).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
