"""AI receptionist: salon knowledge, tools (booking, cancellations, messages), call records,
and the browser test-call API. No LiveKit / OpenAI / Deepgram / ElevenLabs calls are made."""

import base64
import dataclasses
import json
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.enums import (
    ActivityActor,
    AfterHoursMode,
    AppointmentStatus,
    BookingSource,
    CallMode,
    CallOutcome,
    UserRole,
)
from app.main import app
from app.models import (
    ActivityEvent,
    Appointment,
    Business,
    BusinessHours,
    BusinessMembership,
    Call,
    CancellationRequest,
    Customer,
    Notification,
    ReceptionistConfig,
    ReceptionistFaq,
    Service,
    StaffService,
    StaffWorkingHours,
)
from app.services import ai_receptionist as rx
from app.services.booking import _source

TZ = ZoneInfo("Asia/Karachi")
PHONE = "0300 1234567"


@dataclasses.dataclass
class Setup:
    tenant: object
    business_id: uuid.UUID
    service_id: str
    staff_id: str
    call_id: uuid.UUID


def _new_call(db, business_id) -> uuid.UUID:
    call = Call(business_id=business_id, mode=CallMode.BROWSER_TEST, room_name=f"test-{uuid.uuid4().hex}")
    db.add(call)
    db.commit()
    return call.id


@pytest.fixture()
def salon(make_tenant, db) -> Setup:
    """A salon open all day every day, one active stylist offering one service."""
    t = make_tenant()
    bid = t.business_id
    for d in range(7):
        db.add(BusinessHours(business_id=bid, weekday=d, opens_at=time(0, 0), closes_at=time(23, 59)))
        db.add(StaffWorkingHours(staff_id=t.staff_id, weekday=d, opens_at=time(0, 0), closes_at=time(23, 59)))
    svc = Service(business_id=bid, name="Haircut", description="Wash and cut", duration_min=30, price=Decimal("1500"))
    db.add(svc)
    db.flush()
    db.add(StaffService(business_id=bid, staff_id=t.staff_id, service_id=svc.id))
    cfg = ReceptionistConfig(business_id=bid, agent_name="Sana", greeting="Assalam o alaikum, Glow Salon.", is_active=True)
    db.add(cfg)
    db.flush()
    db.add(ReceptionistFaq(business_id=bid, question="Do you have parking?", answer="Yes, free parking at the back.", position=0))
    db.commit()
    return Setup(tenant=t, business_id=bid, service_id=str(svc.id), staff_id=str(t.staff_id), call_id=_new_call(db, bid))


def tomorrow() -> str:
    return (datetime.now(TZ) + timedelta(days=1)).date().isoformat()


def load(db, s: Setup, **config) -> rx.Salon:
    salon = rx.load_salon(db, s.business_id)
    salon.config.update(config)
    return salon


def book(db, s: Setup, salon=None, at="11:00", day=None, call_id=None, phone=PHONE):
    state = rx.CallState(call_id=call_id or s.call_id)
    result = rx.book_appointment(db, salon or load(db, s), state, s.service_id, s.staff_id, day or tomorrow(), at, "Ayesha", phone)
    return result, state


# --- What the AI knows ------------------------------------------------------------------


def test_instructions_contain_only_this_salons_facts(db, salon, make_tenant):
    other = make_tenant()
    db.add(Service(business_id=other.business_id, name="Other Salon Facial", duration_min=60, price=Decimal("9000")))
    db.commit()
    text = rx.build_instructions(load(db, salon))
    assert "Sana" in text and "Haircut" in text and "1,500" in text and salon.service_id in text
    assert "Stylist" in text and "free parking at the back" in text
    assert "Other Salon Facial" not in text
    assert "Reply in the language the caller uses" in text and "Urdu script" in text


def test_closed_with_take_message_blocks_booking(db, salon):
    closed = load(db, salon, after_hours=AfterHoursMode.TAKE_MESSAGE)
    closed.hours = [None] * 7
    assert "CLOSED" in rx.build_instructions(closed)
    assert rx.check_availability(db, closed, salon.service_id, tomorrow())["ok"] is False
    result, _ = book(db, salon, salon=closed)
    assert result["ok"] is False and "closed" in result["error"]
    # BOOK_ONLY still books outside hours.
    book_only = load(db, salon, after_hours=AfterHoursMode.BOOK_ONLY)
    book_only.hours = [None] * 7
    assert rx.check_availability(db, book_only, salon.service_id, tomorrow())["ok"] is True


def test_switched_off_takes_messages_only(db, salon):
    off = load(db, salon, is_active=False)
    assert "switched OFF" in rx.build_instructions(off)
    assert book(db, salon, salon=off)[0]["ok"] is False


# --- Availability ------------------------------------------------------------------------


def test_availability_respects_notice_and_max_days(db, salon):
    result = rx.check_availability(db, load(db, salon), salon.service_id, tomorrow())
    assert result["ok"] and result["times"] and result["times"][0]["staff_name"] == "Stylist"
    far = (datetime.now(TZ) + timedelta(days=40)).date().isoformat()
    assert rx.check_availability(db, load(db, salon), salon.service_id, far)["ok"] is False
    assert rx.check_availability(db, load(db, salon), salon.service_id, "2020-01-01")["ok"] is False
    # Today: nothing earlier than now + min notice.
    today = rx.check_availability(db, load(db, salon, min_notice_hours=3), salon.service_id, datetime.now(TZ).date().isoformat())
    earliest = (datetime.now(TZ) + timedelta(hours=3)).strftime("%H:%M")
    assert all(t["time"] >= earliest for t in today.get("times", []))


def test_availability_reaches_the_evening(db, salon):
    """Real failure from a test call: only the first 12 slots (10:00-12:45) were offered, so the
    agent told a caller asking for 6:30 PM that the evening was full."""
    full = rx.check_availability(db, load(db, salon), salon.service_id, tomorrow())
    assert full["last_free"] > "17:00", full  # the day really has evening slots
    spread = [t["time"] for t in full["times"]]
    assert len(spread) == rx.MAX_SLOTS_OFFERED and spread[0] == full["first_free"] and spread[-1] == full["last_free"]
    assert "note" in full

    evening = rx.check_availability(db, load(db, salon), salon.service_id, tomorrow(), preferred_time="18:30")
    times = [t["time"] for t in evening["times"]]
    assert "18:30" in times and all(t >= "15:00" for t in times) and times == sorted(times)
    assert rx.check_availability(db, load(db, salon), salon.service_id, tomorrow(), preferred_time="6:30 PM")["ok"]  # unparseable: ignored


def test_unknown_or_foreign_service_is_refused(db, salon, make_tenant):
    other = make_tenant()
    foreign = Service(business_id=other.business_id, name="Facial", duration_min=60, price=Decimal("3000"))
    db.add(foreign)
    db.commit()
    assert rx.check_availability(db, load(db, salon), str(foreign.id), tomorrow())["ok"] is False
    assert rx.check_availability(db, load(db, salon), "massage", tomorrow())["ok"] is False
    assert rx.check_availability(db, load(db, salon), "haircut", tomorrow())["ok"] is True  # by name too


# --- Booking --------------------------------------------------------------------------------


def test_booking_is_recorded_as_ai_and_reuses_the_customer(db, salon):
    result, state = book(db, salon, at="11:00")
    assert result["ok"] and result["status"] == "CONFIRMED", result
    appt = db.get(Appointment, uuid.UUID(result["appointment_id"]))
    assert appt.source == BookingSource.AI_CALL and appt.created_by_user_id is None
    assert state.outcome == CallOutcome.BOOKED and state.appointment_id == appt.id
    activity = db.scalars(select(ActivityEvent).where(ActivityEvent.appointment_id == appt.id)).one()
    assert activity.actor == ActivityActor.AI and activity.actor_user_id is None

    second, _ = book(db, salon, at="14:00", call_id=_new_call(db, salon.business_id), phone="+92 300 1234567")
    assert second["ok"]
    customers = db.scalar(select(func.count()).select_from(Customer).where(Customer.business_id == salon.business_id))
    assert customers == 1  # same number, same customer


def test_require_confirmation_books_pending(db, salon):
    result, _ = book(db, salon, salon=load(db, salon, require_confirmation=True))
    assert result["ok"] and result["status"] == "PENDING"
    assert db.get(Appointment, uuid.UUID(result["appointment_id"])).status == AppointmentStatus.PENDING


def test_taken_slot_gives_a_friendly_error(db, salon):
    first, _ = book(db, salon, at="12:00")
    second, _ = book(db, salon, at="12:00", call_id=_new_call(db, salon.business_id), phone="0321 7654321")
    assert first["ok"] and second["ok"] is False and "just taken" in second["error"]


def test_bad_phone_and_booking_off(db, salon):
    result, _ = book(db, salon, phone="hello")
    assert result["ok"] is False
    assert book(db, salon, salon=load(db, salon, allow_booking=False))[0]["ok"] is False


def test_people_still_book_as_owner_or_reception(db, salon):
    for role, expected in ((UserRole.OWNER, BookingSource.OWNER), (UserRole.RECEPTIONIST, BookingSource.RECEPTION)):
        ctx = rx.ai_context(db, salon.business_id)
        ctx.membership, ctx.source, ctx.actor = BusinessMembership(role=role), None, None
        assert _source(ctx) == expected


# --- Existing bookings ------------------------------------------------------------------------


def test_cancellation_goes_to_reception(db, salon):
    booked, _ = book(db, salon, at="15:00")
    found = rx.find_my_appointments(db, load(db, salon), "+923001234567")
    assert [a["appointment_id"] for a in found["appointments"]] == [booked["appointment_id"]]
    assert rx.find_my_appointments(db, load(db, salon), "0333 0000000")["appointments"] == []

    state = rx.CallState(call_id=_new_call(db, salon.business_id))
    assert rx.request_cancellation(db, load(db, salon), state, booked["appointment_id"], "0333 0000000")["ok"] is False  # not their booking
    result = rx.request_cancellation(db, load(db, salon), state, booked["appointment_id"], PHONE, "Feeling unwell")
    assert result["ok"] and state.outcome == CallOutcome.CANCEL_REQUESTED
    request = db.scalars(select(CancellationRequest).where(CancellationRequest.appointment_id == uuid.UUID(booked["appointment_id"]))).one()
    assert request.channel == BookingSource.AI_CALL and request.reason == "Feeling unwell"
    assert db.get(Appointment, uuid.UUID(booked["appointment_id"])).status == AppointmentStatus.CONFIRMED  # reception decides
    again = rx.request_cancellation(db, load(db, salon), state, booked["appointment_id"], PHONE)
    assert again["ok"] and "already" in again["note"]


def test_direct_cancellation_when_reception_review_is_off(db, salon):
    booked, _ = book(db, salon, at="16:00")
    state = rx.CallState(call_id=_new_call(db, salon.business_id))
    result = rx.request_cancellation(db, load(db, salon, send_cancellation_to_reception=False), state, booked["appointment_id"], PHONE)
    assert result["ok"] and state.outcome == CallOutcome.CANCELLED
    db.expire_all()
    assert db.get(Appointment, uuid.UUID(booked["appointment_id"])).status == AppointmentStatus.CANCELLED
    assert rx.request_cancellation(db, load(db, salon, allow_cancellation=False), state, booked["appointment_id"], PHONE)["ok"] is False


# --- Messages, transfers, call records ---------------------------------------------------


def owner_notifications(db, business_id) -> list[str]:
    db.expire_all()
    return list(db.scalars(
        select(Notification.title).join(BusinessMembership, BusinessMembership.id == Notification.membership_id)
        .where(BusinessMembership.business_id == business_id, BusinessMembership.role == UserRole.OWNER)
    ))


def test_message_and_transfer_reach_the_owner(db, salon):
    state = rx.CallState(call_id=salon.call_id)
    assert rx.take_message(db, load(db, salon), state, "Bilal", "0300 9999999", "Please call about bridal packages")["ok"]
    assert rx.request_transfer(db, load(db, salon), state, "wants the manager", "Bilal", "0300 9999999")["ok"]
    titles = owner_notifications(db, salon.business_id)
    assert "Phone message from Bilal" in titles and "Call-back requested" in titles
    assert state.outcome == CallOutcome.TRANSFER_REQUESTED  # ranks above a message
    assert rx.take_message(db, load(db, salon), state, "Bilal", "", "   ")["ok"] is False


def test_finish_call_saves_transcript_and_outcome(db, salon):
    booked, state = book(db, salon, at="17:00")
    transcript = [{"role": "agent", "text": "Assalam o alaikum"}, {"role": "caller", "text": "Kal haircut chahiye"}]
    rx.finish_call(db, state, transcript, {"models": []}, datetime.now(TZ))
    db.expire_all()
    call = db.get(Call, salon.call_id)
    assert call.outcome == CallOutcome.BOOKED and call.appointment_id == uuid.UUID(booked["appointment_id"])
    assert call.transcript == transcript and call.caller_name == "Ayesha" and call.ended_at and call.summary.startswith("Booked Haircut")

    silent = rx.CallState(call_id=_new_call(db, salon.business_id))
    rx.finish_call(db, silent, [{"role": "agent", "text": "Hello?"}], {}, None)
    db.expire_all()
    assert db.get(Call, silent.call_id).outcome == CallOutcome.ABANDONED


def test_finish_call_does_not_claim_an_answer_that_never_came(db, salon):
    """Real failure from test calls: the caller spoke, the model never replied (no OpenAI credits)."""
    greeting_only = [{"role": "agent", "text": "Hello, thank"}, {"role": "caller", "text": "کل شام کا ہیئر کٹ اویلیبل ہے"}]

    unanswered = rx.CallState(call_id=_new_call(db, salon.business_id))
    rx.finish_call(db, unanswered, greeting_only, {}, None)
    failed = rx.CallState(call_id=_new_call(db, salon.business_id), problem="AI service error: language model (OpenAI) has no credits left")
    rx.finish_call(db, failed, greeting_only, {}, None)
    answered = rx.CallState(call_id=_new_call(db, salon.business_id))
    rx.finish_call(db, answered, greeting_only + [{"role": "agent", "text": "جی، شام 5 بجے دستیاب ہے۔"}], {}, None)

    db.expire_all()
    assert db.get(Call, unanswered.call_id).summary == "The receptionist did not reply"
    assert db.get(Call, failed.call_id).summary.startswith("AI service error: language model (OpenAI) has no credits left")
    assert db.get(Call, answered.call_id).summary == "Questions answered"


# --- Test-call API ----------------------------------------------------------------------------


def _jwt_claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def test_test_call_needs_voice_settings(salon):
    r = salon.tenant.owner.post("/api/receptionist/test-call")
    assert r.status_code == 503 and "isn't set up" in r.json()["message"]


def test_test_call_token_is_scoped_to_its_room_and_salon(salon, db, monkeypatch):
    from app.core import config
    from app.services import calls

    on = dataclasses.replace(config.get_settings(), livekit_url="wss://voxdesk-test.livekit.cloud", livekit_api_key="APIkey123", livekit_api_secret="s" * 40)
    monkeypatch.setattr(calls, "get_settings", lambda: on)
    assert salon.tenant.receptionist.post("/api/receptionist/test-call").status_code == 403
    assert salon.tenant.staff.post("/api/receptionist/test-call").status_code == 403

    r = salon.tenant.owner.post("/api/receptionist/test-call")
    assert r.status_code == 201, r.text
    body = r.json()
    call = db.get(Call, uuid.UUID(body["callId"]))
    claims = _jwt_claims(body["token"])
    assert body["url"] == "wss://voxdesk-test.livekit.cloud"
    assert claims["video"]["room"] == call.room_name and claims["video"]["roomJoin"] is True
    dispatch = claims["roomConfig"]["agents"][0]
    assert dispatch["agentName"] == on.voice_agent_name
    # No minutes at all (test tenants skip sign-up's trial): the AI may only take a message.
    assert json.loads(dispatch["metadata"]) == {
        "call_id": str(call.id), "business_id": str(salon.business_id), "mode": "BROWSER_TEST", "allowed_seconds": 0, "message_only": True,
    }
    assert body["messageOnly"] is True
    assert call.mode == CallMode.BROWSER_TEST and call.outcome == CallOutcome.IN_PROGRESS

    from app.services import minutes

    minutes.grant_trial(db, salon.business_id)
    db.commit()
    body = salon.tenant.owner.post("/api/receptionist/test-call").json()
    meta = json.loads(_jwt_claims(body["token"])["roomConfig"]["agents"][0]["metadata"])
    assert meta["allowed_seconds"] == 600 and meta["message_only"] is False and body["messageOnly"] is False


def test_call_log_is_per_salon(salon, db, make_tenant):
    booked, state = book(db, salon, at="18:00")
    rx.finish_call(db, state, [{"role": "caller", "text": "Hi"}], {}, None)
    calls_ = salon.tenant.owner.get("/api/receptionist/calls").json()
    assert any(c["id"] == str(salon.call_id) and c["outcome"] == "BOOKED" for c in calls_)
    detail = salon.tenant.owner.get(f"/api/receptionist/calls/{salon.call_id}").json()
    assert detail["transcript"] == [{"role": "caller", "text": "Hi"}]
    other = make_tenant()
    assert other.owner.get(f"/api/receptionist/calls/{salon.call_id}").status_code == 404
    assert all(c["id"] != str(salon.call_id) for c in other.owner.get("/api/receptionist/calls").json())
    assert salon.tenant.receptionist.get("/api/receptionist/calls").status_code == 403
