"""Calls with the AI receptionist: starting a browser test call (LiveKit room + token) and
reading the call log. The voice agent (backend/voice_agent) fills in each call."""

import json
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.core.config import get_settings
from app.db.enums import CallMode, CallOutcome
from app.models import Call
from app.schemas.calls import CallDetailOut, CallOut, TestCallOut, TranscriptLine
from app.services.auth import AuthContext
from app.services import minutes
from app.services.common import now_utc

TOKEN_TTL = timedelta(minutes=15)  # time to join; the call itself may run longer
STALE_AFTER = timedelta(hours=2)  # a call the agent never finished


def start_test_call(db: Session, ctx: AuthContext) -> TestCallOut:
    s = get_settings()
    if not s.voice_configured:
        raise ApiError(503, "SERVER", "Voice testing isn't set up yet. Add the LiveKit keys to the server settings.")
    from livekit import api  # imported here so the API starts without the voice packages configured

    call = Call(business_id=ctx.business_id, mode=CallMode.BROWSER_TEST, room_name=f"vox-test-{uuid.uuid4().hex}", started_by_user_id=ctx.user.id)
    db.add(call)
    db.commit()

    # The dispatch metadata is part of the signed token, so the browser can't change which
    # salon or call the agent works for, or how long it may talk. The agent checks the call
    # against the calls table too.
    allowed_seconds, message_only = minutes.call_allowance(db, ctx.business_id)
    metadata = json.dumps(
        {
            "call_id": str(call.id), "business_id": str(ctx.business_id), "mode": call.mode.value,
            "allowed_seconds": allowed_seconds, "message_only": message_only,
        }
    )
    token = (
        api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
        .with_identity(f"owner-{ctx.membership.id}")
        .with_ttl(TOKEN_TTL)
        .with_grants(api.VideoGrants(room_join=True, room=call.room_name, can_publish=True, can_subscribe=True))
        .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=s.voice_agent_name, metadata=metadata)]))
        .to_jwt()
    )
    return TestCallOut(call_id=call.id, url=s.livekit_url, token=token, message_only=message_only)


def _out(call: Call) -> CallOut:
    outcome = call.outcome
    if outcome == CallOutcome.IN_PROGRESS and call.created_at < now_utc() - STALE_AFTER:
        outcome = CallOutcome.ABANDONED  # never joined, or the agent stopped mid-call
    return CallOut(
        id=call.id, mode=call.mode, outcome=outcome, caller_name=call.caller_name, caller_phone=call.caller_phone,
        started_at=call.started_at, ended_at=call.ended_at, duration_seconds=call.duration_seconds, summary=call.summary,
        appointment_id=call.appointment_id, created_at=call.created_at,
    )


def list_calls(db: Session, ctx: AuthContext, limit: int = 30) -> list[CallOut]:
    rows = db.scalars(select(Call).where(Call.business_id == ctx.business_id).order_by(Call.created_at.desc()).limit(limit))
    return [_out(c) for c in rows]


def get_call(db: Session, ctx: AuthContext, call_id: uuid.UUID) -> CallDetailOut:
    call = db.scalars(select(Call).where(Call.id == call_id, Call.business_id == ctx.business_id)).first()
    if call is None:
        raise not_found("Call")
    transcript = [TranscriptLine(role=str(t.get("role", "")), text=str(t.get("text", "")), at=t.get("at")) for t in call.transcript or []]
    return CallDetailOut(**_out(call).model_dump(), transcript=transcript)
