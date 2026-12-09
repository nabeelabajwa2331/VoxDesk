"""The owner's team: email invitations for receptionists and staff, and removing access."""

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import BusinessMembership, Staff, StaffInvitation, User

PASSWORD = "team-pass-12"


def new_email() -> str:
    return f"member-{uuid.uuid4().hex[:10]}@example.com"


def invite_token(mail) -> str:
    return re.search(r"/invite/(\S+)", mail.text).group(1)


def new_staff(db, business_id, name="New Stylist") -> uuid.UUID:
    s = Staff(business_id=business_id, name=name, title="Stylist", phone="+923001112299")
    db.add(s)
    db.commit()
    return s.id


def invite(t, outbox, **body):
    r = t.owner.post("/api/team/invitations", json=body)
    assert r.status_code == 201, r.text
    return r.json(), invite_token(outbox[-1])


def test_receptionist_invite_end_to_end(make_tenant, outbox):
    t = make_tenant()
    email = new_email()
    inv, token = invite(t, outbox, email=email, role="RECEPTIONIST", name="Sana")
    assert inv["role"] == "RECEPTIONIST" and "staffId" not in inv
    mail = outbox[-1]
    assert mail.to == email and "invited you" in mail.subject and "receptionist" in mail.text

    guest = TestClient(app)
    preview = guest.get(f"/api/invitations/{token}").json()
    assert preview["role"] == "RECEPTIONIST" and preview["email"] == email and preview["hasAccount"] is False
    assert preview["invitedBy"] == "Owner"

    r = guest.post(f"/api/invitations/{token}/accept", json={"name": "Sana Ali", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "RECEPTIONIST"
    assert guest.get("/api/appointments").status_code == 200  # signed in as reception
    assert TestClient(app).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    # The link is spent.
    assert TestClient(app).get(f"/api/invitations/{token}").status_code == 404
    assert TestClient(app).post(f"/api/invitations/{token}/accept", json={"name": "X", "password": PASSWORD}).status_code == 404


def test_staff_invite_links_the_staff_profile(make_tenant, outbox, db):
    t = make_tenant()
    staff_id = new_staff(db, t.business_id)
    assert next(s for s in t.owner.get("/api/staff").json() if s["id"] == str(staff_id))["login"] == "NONE"

    inv, token = invite(t, outbox, email=new_email(), role="STAFF", staffId=str(staff_id))
    assert inv["name"] == "New Stylist"
    assert next(s for s in t.owner.get("/api/staff").json() if s["id"] == str(staff_id))["login"] == "INVITED"

    guest = TestClient(app)
    r = guest.post(f"/api/invitations/{token}/accept", json={"password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "STAFF" and r.json()["user"]["staffId"] == str(staff_id)
    assert next(s for s in t.owner.get("/api/staff").json() if s["id"] == str(staff_id))["login"] == "ACTIVE"
    r = t.owner.post("/api/team/invitations", json={"email": new_email(), "role": "STAFF", "staffId": str(staff_id)})
    assert r.status_code == 409 and "already has a login" in r.json()["message"]


def test_invite_rules(make_tenant, outbox, db):
    t, other = make_tenant(), make_tenant()
    other_staff = new_staff(db, other.business_id)
    # Another salon's staff profile looks like it doesn't exist.
    assert t.owner.post("/api/team/invitations", json={"email": new_email(), "role": "STAFF", "staffId": str(other_staff)}).status_code == 404
    assert t.owner.post("/api/team/invitations", json={"email": new_email(), "role": "STAFF"}).status_code == 422
    r = t.owner.post("/api/team/invitations", json={"email": new_email(), "role": "RECEPTIONIST", "staffId": str(t.staff_id)})
    assert r.status_code == 422
    assert t.owner.post("/api/team/invitations", json={"email": new_email(), "role": "OWNER"}).status_code == 422
    assert t.owner.post("/api/team/invitations", json={"email": "nope", "role": "RECEPTIONIST"}).status_code == 422
    # Already on the team.
    r = t.owner.post("/api/team/invitations", json={"email": t.owner_email, "role": "RECEPTIONIST"})
    assert r.status_code == 409 and "already on your team" in r.json()["message"]
    # Only the owner manages the team.
    for client in (t.receptionist, t.staff):
        assert client.get("/api/team").status_code == 403
        assert client.post("/api/team/invitations", json={"email": new_email(), "role": "RECEPTIONIST"}).status_code == 403
    assert outbox == []


def test_reinviting_replaces_the_old_link_and_resend_and_revoke(make_tenant, outbox):
    t = make_tenant()
    email = new_email()
    first, first_token = invite(t, outbox, email=email, role="RECEPTIONIST")
    second, second_token = invite(t, outbox, email=email, role="RECEPTIONIST")
    assert TestClient(app).get(f"/api/invitations/{first_token}").status_code == 404
    assert [i["id"] for i in t.owner.get("/api/team").json()["invitations"]] == [second["id"]]

    r = t.owner.post(f"/api/team/invitations/{second['id']}/resend")
    assert r.status_code == 200
    third_token = invite_token(outbox[-1])
    assert TestClient(app).get(f"/api/invitations/{second_token}").status_code == 404
    assert TestClient(app).get(f"/api/invitations/{third_token}").status_code == 200

    assert t.owner.post(f"/api/team/invitations/{second['id']}/revoke").status_code == 204
    assert TestClient(app).get(f"/api/invitations/{third_token}").status_code == 404
    assert t.owner.get("/api/team").json()["invitations"] == []


def test_expired_invitation_fails(make_tenant, outbox, db):
    t = make_tenant()
    inv, token = invite(t, outbox, email=new_email(), role="RECEPTIONIST")
    row = db.get(StaffInvitation, uuid.UUID(inv["id"]))
    row.created_at = datetime.now(UTC) - timedelta(days=8)  # sent 8 days ago, so it ran out yesterday
    row.expires_at = datetime.now(UTC) - timedelta(days=1)
    db.commit()
    assert TestClient(app).post(f"/api/invitations/{token}/accept", json={"name": "Late", "password": PASSWORD}).status_code == 404


def test_existing_account_joins_with_its_own_password(make_tenant, outbox, db):
    a, b = make_tenant(), make_tenant()
    # b's receptionist also works at salon a.
    email = db.scalars(
        select(User.email).join(BusinessMembership, BusinessMembership.user_id == User.id)
        .where(BusinessMembership.business_id == b.business_id, BusinessMembership.role == "RECEPTIONIST")
    ).one()
    before = db.scalars(select(User.password_hash).where(User.email == email)).one()
    _, token = invite(a, outbox, email=email, role="RECEPTIONIST")
    assert TestClient(app).get(f"/api/invitations/{token}").json()["hasAccount"] is True

    guest = TestClient(app)
    r = guest.post(f"/api/invitations/{token}/accept", json={"password": "not-their-password"})
    assert r.status_code == 401
    r = guest.post(f"/api/invitations/{token}/accept", json={"password": "test-password-1", "name": "Ignored"})
    assert r.status_code == 200 and r.json()["business"]["id"] == str(a.business_id)
    db.expire_all()
    assert db.scalars(select(User.password_hash).where(User.email == email)).one() == before


def test_removing_access_ends_sessions_and_restoring_works(make_tenant, outbox):
    t = make_tenant()
    email = new_email()
    _, token = invite(t, outbox, email=email, role="RECEPTIONIST")
    desk = TestClient(app)
    desk.post(f"/api/invitations/{token}/accept", json={"name": "Desk", "password": PASSWORD})
    member = next(m for m in t.owner.get("/api/team").json()["members"] if m["email"] == email)

    assert t.owner.post(f"/api/team/members/{member['id']}/deactivate").status_code == 204
    assert desk.get("/api/auth/session").status_code == 401  # signed out at once
    assert TestClient(app).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 403
    r = t.owner.post("/api/team/invitations", json={"email": email, "role": "RECEPTIONIST"})
    assert r.status_code == 409 and "Restore their access" in r.json()["message"]

    assert t.owner.post(f"/api/team/members/{member['id']}/activate").status_code == 204
    assert TestClient(app).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_owner_cannot_lock_themselves_out_or_touch_other_salons(make_tenant):
    a, b = make_tenant(), make_tenant()
    me = next(m for m in a.owner.get("/api/team").json()["members"] if m["isYou"])
    assert a.owner.post(f"/api/team/members/{me['id']}/deactivate").status_code == 409
    b_member = b.owner.get("/api/team").json()["members"][0]
    assert a.owner.post(f"/api/team/members/{b_member['id']}/deactivate").status_code == 404
    assert all(m["email"] != b.owner_email for m in a.owner.get("/api/team").json()["members"])
