"""Routes for activity, notifications, analytics, receptionist settings and integrations."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db import get_db
from app.db.enums import UserRole
from app.schemas.workspace import (
    ActivityOut,
    AnalyticsOut,
    IntegrationOut,
    NotificationOut,
    ReceptionistConfigIn,
    ReceptionistConfigOut,
    TestMessageIn,
    TestReplyOut,
)
from app.core import ratelimit
from app.schemas.calls import CallDetailOut, CallOut, TestCallOut
from app.services import analytics, calls, feed, integrations, receptionist
from app.services.auth import AuthContext

OWNER = require_roles(UserRole.OWNER)
FRONT_DESK = require_roles(UserRole.OWNER, UserRole.RECEPTIONIST)
ANYONE = require_roles()

router = APIRouter()


@router.get("/activity", response_model=list[ActivityOut], tags=["feed"])
def activity(limit: Annotated[int, Query(ge=1, le=200)] = 20, ctx: AuthContext = Depends(FRONT_DESK), db: Session = Depends(get_db)):
    return feed.list_activity(db, ctx, limit)


@router.get("/notifications", response_model=list[NotificationOut], tags=["feed"])
def notifications(ctx: AuthContext = Depends(ANYONE), db: Session = Depends(get_db)):
    return feed.list_notifications(db, ctx)


@router.post("/notifications/read-all", status_code=204, tags=["feed"])
def read_all(ctx: AuthContext = Depends(ANYONE), db: Session = Depends(get_db)) -> Response:
    feed.mark_all_read(db, ctx)
    return Response(status_code=204)


@router.get("/analytics", response_model=AnalyticsOut, tags=["analytics"])
def get_analytics(from_: Annotated[date, Query(alias="from")], to: date, ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return analytics.get_analytics(db, ctx, from_, to)


@router.get("/receptionist", response_model=ReceptionistConfigOut, tags=["receptionist"])
def get_receptionist(ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return receptionist.get_config(db, ctx)


@router.put("/receptionist", response_model=ReceptionistConfigOut, tags=["receptionist"])
def put_receptionist(body: ReceptionistConfigIn, ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return receptionist.update_config(db, ctx, body)


@router.post("/receptionist/test", response_model=TestReplyOut, tags=["receptionist"])
def test_receptionist(body: TestMessageIn, ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return receptionist.test_reply(db, ctx, body.message)


@router.post("/receptionist/test-call", response_model=TestCallOut, status_code=201, tags=["receptionist"])
def start_test_call(ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    """Owner talks to the AI receptionist from the browser (LiveKit room + join token)."""
    ratelimit.check(f"test-call:business:{ctx.business_id}", limit=20, window_seconds=3600)
    return calls.start_test_call(db, ctx)


@router.get("/receptionist/calls", response_model=list[CallOut], tags=["receptionist"])
def list_calls(ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return calls.list_calls(db, ctx)


@router.get("/receptionist/calls/{call_id}", response_model=CallDetailOut, tags=["receptionist"])
def get_call(call_id: uuid.UUID, ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return calls.get_call(db, ctx, call_id)


@router.get("/integrations", response_model=list[IntegrationOut], tags=["integrations"])
def list_integrations(ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return integrations.list_integrations(db, ctx)


@router.post("/integrations/{provider}/connect", response_model=IntegrationOut, tags=["integrations"])
def connect(provider: str, ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return integrations.connect(db, ctx, provider)


@router.post("/integrations/{provider}/disconnect", response_model=IntegrationOut, tags=["integrations"])
def disconnect(provider: str, ctx: AuthContext = Depends(OWNER), db: Session = Depends(get_db)):
    return integrations.disconnect(db, ctx, provider)
