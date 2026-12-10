import uuid

from pydantic import Field

from app.db.enums import CallMode, CallOutcome
from app.schemas.common import OMIT_IF_NONE, CamelModel, UtcDateTime


class TestCallOut(CamelModel):
    """What the browser needs to join the test call's LiveKit room."""

    call_id: uuid.UUID
    url: str
    token: str
    # Out of minutes: the AI will only take a message and end the call within a minute.
    message_only: bool = False


class TranscriptLine(CamelModel):
    role: str  # "caller" | "agent"
    text: str
    at: str | None = Field(**OMIT_IF_NONE)


class CallOut(CamelModel):
    id: uuid.UUID
    mode: CallMode
    outcome: CallOutcome
    caller_name: str | None = Field(**OMIT_IF_NONE)
    caller_phone: str | None = Field(**OMIT_IF_NONE)
    started_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    ended_at: UtcDateTime | None = Field(**OMIT_IF_NONE)
    duration_seconds: int | None = Field(**OMIT_IF_NONE)
    summary: str | None = Field(**OMIT_IF_NONE)
    appointment_id: uuid.UUID | None = Field(**OMIT_IF_NONE)
    created_at: UtcDateTime


class CallDetailOut(CallOut):
    transcript: list[TranscriptLine]
