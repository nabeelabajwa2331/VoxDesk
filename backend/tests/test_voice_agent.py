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


def test_language_model_follows_llm_provider():
    from dataclasses import replace

    from livekit.plugins import google, openai

    from app.core.config import get_settings
    from voice_agent.agent import _llm

    s = replace(get_settings(), google_api_key="test-key", openai_api_key="test-key")
    from livekit.agents.llm import FallbackAdapter

    assert isinstance(_llm(replace(s, llm_provider="gemini", gemini_model="gemini-3.5-flash")), google.LLM)
    chain = _llm(replace(s, llm_provider="gemini", gemini_model="gemini-3.5-flash-lite, gemini-3.5-flash"))
    assert isinstance(chain, FallbackAdapter) and [m.model for m in chain._llm_instances] == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]
    assert isinstance(_llm(replace(s, llm_provider="openai")), openai.LLM)
    try:
        _llm(replace(s, llm_provider="nope"))
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_voice_follows_tts_provider():
    from dataclasses import replace

    import pytest
    from livekit.plugins import azure, elevenlabs

    from app.core.config import get_settings
    from voice_agent.agent import _tts

    s = replace(get_settings(), azure_speech_key="test-key", azure_speech_region="eastus", eleven_api_key="test-key")
    voice = _tts(replace(s, tts_provider="azure", azure_voice="ur-PK-UzmaNeural"))
    assert isinstance(voice, azure.TTS) and str(voice._opts.language).lower() == "ur-pk"  # not the plugin's en-US default
    assert str(_tts(replace(s, tts_provider="azure", azure_voice="ur-IN-GulNeural"))._opts.language).lower() == "ur-in"
    assert isinstance(_tts(replace(s, tts_provider="elevenlabs")), elevenlabs.TTS)
    with pytest.raises(ValueError):
        _tts(replace(s, tts_provider="nope"))


def test_service_failures_are_described_for_the_owner():
    from types import SimpleNamespace

    from livekit.agents import APIStatusError

    from voice_agent.agent import _describe_failure

    def err(kind, status, body):
        return SimpleNamespace(type=kind, recoverable=False, error=APIStatusError("error", status_code=status, body=body))

    no_credits = err("llm_error", 429, {"code": "credit_balance_exhausted", "type": "insufficient_quota"})
    assert _describe_failure(no_credits) == "AI service error: language model (Gemini) has no credits or free quota left"
    free_tier_used_up = err("llm_error", 429, {"status": "RESOURCE_EXHAUSTED"})
    assert "free quota" in _describe_failure(free_tier_used_up)
    assert _describe_failure(err("tts_error", 401, None)) == "AI service error: voice (Azure) rejected the API key"
    assert _describe_failure(err("stt_error", 500, None)) == "AI service error: speech-to-text (Deepgram) failed"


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
