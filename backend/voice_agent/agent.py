"""The LiveKit side of the AI receptionist: joins a call's room, wires speech-to-text, the
language model and text-to-speech together, exposes the receptionist tools, and saves the
call when it ends. All salon knowledge and actions live in app/services/ai_receptionist.py.
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime

from livekit.agents import Agent, AgentServer, AgentSession, ConversationItemAddedEvent, JobContext, RunContext, function_tool
from livekit.agents.llm import ChatMessage
from livekit.plugins import deepgram, elevenlabs, openai, silero

from app.core.config import get_settings
from app.db import new_session
from app.db.enums import CallMode, CallOutcome
from app.models import Call
from app.services import ai_receptionist as rx
from app.services.common import now_utc

log = logging.getLogger("voxdesk.voice")
server = AgentServer()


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
    async def check_availability(self, context: RunContext, service_id: str, date: str, staff_id: str | None = None) -> dict:
        """Find free appointment times for a service on one day.

        Args:
            service_id: The id of the service from the services list.
            date: The day, as YYYY-MM-DD.
            staff_id: Optional id of a preferred staff member; leave empty for anyone.
        """
        return await self._do(rx.check_availability, service_id, date, staff_id)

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


def _session_components():
    s = get_settings()
    return dict(
        stt=deepgram.STT(**_given(model=s.deepgram_model, language=s.deepgram_language, api_key=s.deepgram_api_key)),
        llm=openai.LLM(**_given(model=s.openai_model, api_key=s.openai_api_key)),
        tts=elevenlabs.TTS(**_given(model=s.elevenlabs_model, voice_id=s.elevenlabs_voice_id, api_key=s.eleven_api_key)),
        vad=silero.VAD.load(),
    )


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

    session = AgentSession(**_session_components())

    @session.on("conversation_item_added")
    def _on_item(event: ConversationItemAddedEvent) -> None:
        item = event.item
        if isinstance(item, ChatMessage) and item.text_content:
            transcript.append({"role": "caller" if item.role == "user" else "agent", "text": item.text_content, "at": now_utc().isoformat()})

    async def _save() -> None:
        await asyncio.to_thread(_with_db, rx.finish_call, state, transcript, _usage(session), started)

    ctx.add_shutdown_callback(_save)
    await session.start(agent=Receptionist(salon, state), room=ctx.room)
    session.say(salon.config["greeting"])
