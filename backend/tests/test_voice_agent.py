"""The LiveKit agent class, without audio or network: it exposes the receptionist tools and
they reach the database through app/services/ai_receptionist.py."""

import asyncio
import uuid

from app.db.enums import CallMode, CallOutcome
from app.models import Call
from app.services import ai_receptionist as rx
from tests.test_ai_receptionist import salon, tomorrow  # noqa: F401  (fixture)


def test_agent_exposes_the_tools_and_instructions(db, salon):  # noqa: F811
    from voice_agent.agent import Receptionist

    agent = Receptionist(rx.load_salon(db, salon.business_id), rx.CallState(call_id=salon.call_id))
    names = {t.info.name if hasattr(t, "info") else getattr(t, "name", None) for t in agent.tools}
    assert {"check_availability", "book_appointment", "find_my_appointments", "request_cancellation", "take_message", "request_transfer"} <= names
    assert "Haircut" in agent.instructions


def test_tool_call_reaches_the_database(db, salon):  # noqa: F811
    from voice_agent.agent import Receptionist

    agent = Receptionist(rx.load_salon(db, salon.business_id), rx.CallState(call_id=salon.call_id))
    result = asyncio.run(agent.check_availability(None, salon.service_id, tomorrow()))
    assert result["ok"] and result["times"]
    booked = asyncio.run(agent.book_appointment(None, salon.service_id, salon.staff_id, tomorrow(), result["times"][0]["time"], "Hina", "0300 5555555"))
    assert booked["ok"] and agent.state.outcome == CallOutcome.BOOKED


def test_agent_refuses_a_call_of_another_salon(db, salon, make_tenant):  # noqa: F811
    from voice_agent.agent import _open_call

    other = make_tenant()
    try:
        _open_call(db, salon.call_id, other.business_id)
        raise AssertionError("expected PermissionError")
    except PermissionError:
        pass
    test_salon = _open_call(db, salon.call_id, salon.business_id)
    assert test_salon.config["is_active"] is True  # test calls work before the receptionist is switched on
    finished = Call(business_id=salon.business_id, mode=CallMode.BROWSER_TEST, room_name=f"t-{uuid.uuid4().hex}", outcome=CallOutcome.BOOKED)
    db.add(finished)
    db.commit()
    try:
        _open_call(db, finished.id, salon.business_id)
        raise AssertionError("expected PermissionError")
    except PermissionError:
        pass
