"""The LiveKit side of the AI receptionist: joins a call's room, wires speech-to-text, the
language model and text-to-speech together, exposes the receptionist tools, and saves the
call when it ends. All salon knowledge and actions live in app/services/ai_receptionist.py.
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime

from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    ErrorEvent,
    JobContext,
    JobProcess,
    RunContext,
    function_tool,
)
from livekit.agents import llm
from livekit.agents.llm import ChatMessage
from livekit.agents.types import APIConnectOptions
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.plugins import azure, deepgram, elevenlabs, google, openai, silero

from app.core.config import get_settings
from app.db import new_session
from app.db.enums import CallMode, CallOutcome
from app.models import Call
from app.services import ai_receptionist as rx
from app.services.common import now_utc

log = logging.getLogger("voxdesk.voice")
# Keep one process ready with the models loaded, so a call doesn't wait for them.
server = AgentServer(num_idle_processes=1)


def _prewarm(proc: JobProcess) -> None:
    """Runs once per worker process, before any call: load the voice-activity model."""
    proc.userdata["vad"] = silero.VAD.load()


server.setup_fnc = _prewarm


def _with_db(fn, *args, **kwargs):
    with new_session() as db:
        return fn(db, *args, **kwargs)


def _open_call(db, call_id: uuid.UUID, business_id: uuid.UUID) -> rx.Salon:
    """The room metadata names the call; it must match a call of that business still in progress."""
    call = db.get(Call, call_id)
    if call is None or call.business_id != business_id or call.outcome != CallOutcome.IN_PROGRESS:
        raise PermissionError("Unknown or finished call")
    call.started_at = now_utc()
    test = call.mode == CallMode.BROWSER_TEST
    db.commit()
    salon = rx.load_salon(db, business_id)
    if test:  # owners try the receptionist before switching it on
        salon.config["is_active"] = True
    return salon


class Receptionist(Agent):
    def __init__(self, salon: rx.Salon, state: rx.CallState) -> None:
        super().__init__(instructions=rx.build_instructions(salon))
        self.salon, self.state = salon, state

    async def _do(self, fn, *args, **kwargs) -> dict:
        try:
            return await asyncio.to_thread(_with_db, fn, self.salon, *args, **kwargs)
        except Exception:  # never let a bug end the call; the model apologises instead
            log.exception("receptionist tool failed")
            return {"ok": False, "error": "Something went wrong on our side. Offer to take a message."}

    @function_tool()
    async def check_availability(
        self, context: RunContext, service_id: str, date: str, staff_id: str | None = None, preferred_time: str | None = None
    ) -> dict:
        """Find free appointment times for a service on one day.

        Args:
            service_id: The id of the service from the services list.
            date: The day, as YYYY-MM-DD.
            staff_id: Optional id of a preferred staff member; leave empty for anyone.
            preferred_time: The time the caller asked for, as HH:MM in 24-hour form (e.g. 18:30 for
                6:30 PM, about 18:00 for "evening"); returns the free times closest to it.
        """
        return await self._do(rx.check_availability, service_id, date, staff_id, preferred_time)

    @function_tool()
    async def book_appointment(
        self, context: RunContext, service_id: str, staff_id: str, date: str, time: str, caller_name: str, caller_phone: str, notes: str | None = None
    ) -> dict:
        """Book an appointment, only after the caller has confirmed the details.

        Args:
            service_id: The id of the service.
            staff_id: The id of the staff member from check_availability.
            date: The day, as YYYY-MM-DD.
            time: The start time, as HH:MM in 24-hour form, from check_availability.
            caller_name: The caller's name.
            caller_phone: The caller's phone number, e.g. 0300 1234567.
            notes: Anything the caller asked the salon to know.
        """
        return await self._do(rx.book_appointment, self.state, service_id, staff_id, date, time, caller_name, caller_phone, notes)

    @function_tool()
    async def find_my_appointments(self, context: RunContext, caller_phone: str) -> dict:
        """Look up the caller's upcoming appointments by their phone number.

        Args:
            caller_phone: The phone number the booking was made with.
        """
        return await self._do(rx.find_my_appointments, caller_phone)

    @function_tool()
    async def request_cancellation(self, context: RunContext, appointment_id: str, caller_phone: str, reason: str | None = None) -> dict:
        """Cancel, or ask reception to cancel, one of the caller's upcoming appointments.

        Args:
            appointment_id: The appointment id from find_my_appointments.
            caller_phone: The caller's phone number (must match the booking).
            reason: Why they are cancelling, if they said.
        """
        return await self._do(rx.request_cancellation, self.state, appointment_id, caller_phone, reason or "")

    @function_tool()
    async def take_message(self, context: RunContext, caller_name: str, caller_phone: str, message: str) -> dict:
        """Pass a message to the salon owner, who will get back to the caller.

        Args:
            caller_name: The caller's name.
            caller_phone: A number to call back on.
            message: The message, in the caller's words.
        """
        return await self._do(rx.take_message, self.state, caller_name, caller_phone, message)

    @function_tool()
    async def request_transfer(self, context: RunContext, reason: str, caller_name: str | None = None, caller_phone: str | None = None) -> dict:
        """The caller wants to speak to a person or the manager.

        Args:
            reason: What they need.
            caller_name: The caller's name, if known.
            caller_phone: A number to call back on, if known.
        """
        return await self._do(rx.request_transfer, self.state, reason, caller_name or "", caller_phone or "")


def _given(**kwargs) -> dict:
    """Only pass settings that are set; otherwise each plugin uses its own default / env var."""
    return {k: v for k, v in kwargs.items() if v}


def _llm(s):
    """The language model, chosen with LLM_PROVIDER in .env."""
    if s.llm_provider == "openai":
        return openai.LLM(**_given(model=s.openai_model, api_key=s.openai_api_key))
    if s.llm_provider == "gemini":
        thinking = {"thinking_level": s.gemini_thinking} if s.gemini_thinking else None
        models = [m.strip() for m in s.gemini_model.split(",") if m.strip()]
        llms = [google.LLM(**_given(model=m, api_key=s.google_api_key, thinking_config=thinking)) for m in models]
        if len(llms) == 1:
            return llms[0]
        # The free tier allows ~20 requests a day *per model* and sometimes queues requests for
        # many seconds: move on to the next model when one is used up, overloaded or slow, and
        # stay there (sticky) rather than spending the quota probing the earlier ones each turn.
        return llm.FallbackAdapter(llms, attempt_timeout=20.0, first_token_timeout=12.0, sticky=True)
    raise ValueError(f"LLM_PROVIDER must be 'gemini' or 'openai', not {s.llm_provider!r}")


# A slow free-tier model can take 10+ seconds to start answering, so allow 30 s; no retries,
# since a retry repeats the wait and spends another request of the daily quota.
CONN_OPTIONS = SessionConnectOptions(llm_conn_options=APIConnectOptions(timeout=30.0, max_retry=0))


def _tts(s):
    """The voice, chosen with TTS_PROVIDER in .env."""
    if s.tts_provider == "azure":
        # The plugin labels speech en-US unless told otherwise, which makes Azure read numbers,
        # times and dates the English way: take the language from the voice (ur-PK-UzmaNeural -> ur-PK).
        language = "-".join(s.azure_voice.split("-")[:2])
        return azure.TTS(**_given(voice=s.azure_voice, language=language, speech_key=s.azure_speech_key, speech_region=s.azure_speech_region))
    if s.tts_provider == "elevenlabs":
        return elevenlabs.TTS(**_given(model=s.elevenlabs_model, voice_id=s.elevenlabs_voice_id, api_key=s.eleven_api_key))
    raise ValueError(f"TTS_PROVIDER must be 'azure' or 'elevenlabs', not {s.tts_provider!r}")


def _session_components(vad=None):
    s = get_settings()
    return dict(
        stt=deepgram.STT(**_given(model=s.deepgram_model, language=s.deepgram_language, api_key=s.deepgram_api_key)),
        llm=_llm(s),
        tts=_tts(s),
        vad=vad or silero.VAD.load(),
    )


SERVICE_DOWN_APOLOGY = (
    "معذرت، ہمارے سسٹم میں ابھی تکنیکی مسئلہ ہے۔ براہِ کرم تھوڑی دیر بعد دوبارہ کال کریں۔ "
    "Sorry, we're having a technical problem. Please call again a little later."
)
_SERVICE_NAMES = {"stt_error": "speech-to-text (Deepgram)"}
_LLM_NAMES = {"gemini": "Gemini", "openai": "OpenAI"}
_TTS_NAMES = {"azure": "Azure", "elevenlabs": "ElevenLabs"}


def _describe_failure(err) -> str:
    """A one-line reason the owner can act on, e.g. 'AI service error: language model (Gemini) has no credits left'."""
    kind = getattr(err, "type", "")
    if kind == "llm_error":
        provider = get_settings().llm_provider
        service = f"language model ({_LLM_NAMES.get(provider, provider)})"
    elif kind == "tts_error":
        provider = get_settings().tts_provider
        service = f"voice ({_TTS_NAMES.get(provider, provider)})"
    else:
        service = _SERVICE_NAMES.get(kind, "AI service")
    cause = getattr(err, "error", err)
    text = f"{cause} {getattr(cause, 'body', '')}".lower()
    status = getattr(cause, "status_code", None)
    if "insufficient_quota" in text or "credit" in text or "quota" in text or "resource_exhausted" in text:
        reason = "has no credits or free quota left"
    elif status in (401, 403):
        reason = "rejected the API key"
    elif status == 429:
        reason = "is rate limiting requests"
    else:
        reason = "failed"
    return f"AI service error: {service} {reason}"


# Out of minutes: the AI only takes a message and the call ends this long after.
WRAP_UP_SECONDS = 60
MINUTES_UP_PROMPT = (
    "The salon's AI minutes have just run out. In one short sentence, tell the caller you need to end the call"
    " in a moment, and offer to take a message for the salon (name, number, what they need)."
)
GOODBYE = "شکریہ، سیلون آپ سے جلد رابطہ کرے گا۔ اللہ حافظ۔ Thank you for calling, goodbye."


def _call_limits(meta: dict) -> tuple[int | None, bool]:
    """(seconds the AI may talk normally, message_only) from the signed dispatch metadata.
    None: a call started before minutes were metered, so no limit."""
    allowed = meta.get("allowed_seconds")
    return (None if allowed is None else max(0, int(allowed))), bool(meta.get("message_only"))


async def _enforce_minutes(ctx: JobContext, session: AgentSession, agent: "Receptionist", allowed: int | None, message_only: bool) -> None:
    """Switch to message-only when the minutes run out, then end the call WRAP_UP_SECONDS later."""
    if not message_only:
        if allowed is None:
            return
        await asyncio.sleep(allowed)
        agent.salon.config["minutes_used_up"] = True
        agent.update_instructions(rx.build_instructions(agent.salon))
        session.generate_reply(instructions=MINUTES_UP_PROMPT)
    await asyncio.sleep(WRAP_UP_SECONDS)
    await session.say(GOODBYE, allow_interruptions=False, add_to_chat_ctx=False).wait_for_playout()
    ctx.shutdown("AI minutes used up")


def _usage(session: AgentSession) -> dict:
    """Model usage for cost tracking, kept as plain JSON whatever shape the SDK reports."""
    try:
        usage = getattr(session, "usage", None)
        models = getattr(usage, "model_usage", None) or []
        return {"models": [json.loads(json.dumps(getattr(m, "__dict__", {}), default=str)) for m in models]}
    except Exception:  # noqa: BLE001 - usage is nice to have, never worth failing the save
        return {}


@server.rtc_session(agent_name=get_settings().voice_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    meta = json.loads(ctx.job.metadata or "{}")
    call_id, business_id = uuid.UUID(meta["call_id"]), uuid.UUID(meta["business_id"])
    salon = await asyncio.to_thread(_with_db, _open_call, call_id, business_id)
    state = rx.CallState(call_id=call_id)
    transcript: list[dict] = []
    started: datetime = now_utc()

    session = AgentSession(**_session_components(ctx.proc.userdata.get("vad")), conn_options=CONN_OPTIONS)

    @session.on("conversation_item_added")
    def _on_item(event: ConversationItemAddedEvent) -> None:
        item = event.item
        if isinstance(item, ChatMessage) and item.text_content:
            transcript.append({"role": "caller" if item.role == "user" else "agent", "text": item.text_content, "at": now_utc().isoformat()})

    @session.on("error")
    def _on_error(event: ErrorEvent) -> None:
        err = event.error
        if getattr(err, "recoverable", True) or state.problem:
            return  # retries are still running, or we already told the caller
        state.problem = _describe_failure(err)
        log.error("call %s: %s (%s)", call_id, state.problem, getattr(err, "error", err))
        if getattr(err, "type", "") == "llm_error":  # the voice still works: don't leave the caller in silence
            session.say(SERVICE_DOWN_APOLOGY, allow_interruptions=False, add_to_chat_ctx=False)

    async def _save() -> None:
        await asyncio.to_thread(_with_db, rx.finish_call, state, transcript, _usage(session), started)

    ctx.add_shutdown_callback(_save)
    allowed, message_only = _call_limits(meta)
    if message_only:  # out of minutes before the call started
        salon.config["minutes_used_up"] = True
    agent = Receptionist(salon, state)
    # record=False: no audio recording is kept (the transcript is saved instead), which
    # saves disk space and doesn't store callers' voices with LiveKit.
    await session.start(agent=agent, room=ctx.room, record=False)
    # The greeting always plays in full; background noise can't cut it off.
    session.say(salon.config["greeting"], allow_interruptions=False)
    limiter = asyncio.create_task(_enforce_minutes(ctx, session, agent, allowed, message_only))

    async def _stop_limiter() -> None:
        limiter.cancel()

    ctx.add_shutdown_callback(_stop_limiter)
