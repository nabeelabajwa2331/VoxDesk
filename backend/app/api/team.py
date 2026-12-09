import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.auth import _client_ip, _start_session
from app.api.deps import require_roles
from app.core import mailer, ratelimit
from app.db import get_db
from app.db.enums import UserRole
from app.schemas.session import SessionOut
from app.schemas.team import AcceptInviteIn, InvitationOut, InvitationPreviewOut, InviteIn, TeamOut
from app.services import team
from app.services.auth import AuthContext

# The owner's team. Every query is scoped to ctx.business_id.
router = APIRouter(prefix="/team", tags=["team"])
owner_only = require_roles(UserRole.OWNER)


@router.get("", response_model=TeamOut)
def get_team(ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> TeamOut:
    return team.list_team(db, ctx)


@router.post("/invitations", response_model=InvitationOut, status_code=201)
def invite(body: InviteIn, background: BackgroundTasks, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> InvitationOut:
    ratelimit.check(f"invite:business:{ctx.business_id}", limit=50, window_seconds=3600)
    out, mail = team.invite(db, ctx, body)
    background.add_task(mailer.send, mail)
    return out


@router.post("/invitations/{invitation_id}/resend", response_model=InvitationOut)
def resend(invitation_id: uuid.UUID, background: BackgroundTasks, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> InvitationOut:
    ratelimit.check(f"invite:business:{ctx.business_id}", limit=50, window_seconds=3600)
    out, mail = team.resend(db, ctx, invitation_id)
    background.add_task(mailer.send, mail)
    return out


@router.post("/invitations/{invitation_id}/revoke", status_code=204)
def revoke(invitation_id: uuid.UUID, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> Response:
    team.revoke(db, ctx, invitation_id)
    return Response(status_code=204)


@router.post("/members/{membership_id}/deactivate", status_code=204)
def deactivate(membership_id: uuid.UUID, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> Response:
    team.set_member_active(db, ctx, membership_id, False)
    return Response(status_code=204)


@router.post("/members/{membership_id}/activate", status_code=204)
def activate(membership_id: uuid.UUID, ctx: AuthContext = Depends(owner_only), db: Session = Depends(get_db)) -> Response:
    team.set_member_active(db, ctx, membership_id, True)
    return Response(status_code=204)


# Opened from the email link; no sign-in. The token is the only credential.
invitations = APIRouter(prefix="/invitations", tags=["team"])


@invitations.get("/{token}", response_model=InvitationPreviewOut)
def preview(token: str, request: Request, db: Session = Depends(get_db)) -> InvitationPreviewOut:
    ratelimit.check(f"invite-view:ip:{_client_ip(request) or 'unknown'}", limit=60, window_seconds=3600)
    return team.preview(db, token)


@invitations.post("/{token}/accept", response_model=SessionOut)
def accept(token: str, body: AcceptInviteIn, request: Request, response: Response, db: Session = Depends(get_db)) -> SessionOut:
    ratelimit.check(f"invite-accept:ip:{_client_ip(request) or 'unknown'}", f"invite-accept:token:{token[:16]}", limit=10, window_seconds=15 * 60)
    ctx, session_token_value = team.accept(db, token, body, _client_ip(request), request.headers.get("user-agent"))
    return _start_session(request, response, db, ctx, session_token_value)
