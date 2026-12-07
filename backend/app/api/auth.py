import ipaddress

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_auth, session_token
from app.core.config import get_settings
from app.db import get_db
from app.schemas.session import ChangePasswordIn, LoginIn, SessionOut, UserOut
from app.services import auth as auth_service
from app.services.auth import AuthContext
from app.services.business import business_out

router = APIRouter(prefix="/auth", tags=["auth"])


def session_out(db: Session, ctx: AuthContext) -> SessionOut:
    user = UserOut(
        id=ctx.user.id,
        business_id=ctx.business_id,
        name=ctx.user.name,
        email=ctx.user.email,
        phone=ctx.user.phone or "",
        role=ctx.role,
        staff_id=ctx.staff_id,
    )
    return SessionOut(user=user, business=business_out(db, ctx.business))


def _client_ip(request: Request) -> str | None:
    """The peer address if it is a real IP (the column is INET); None for test clients or sockets."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.session_cookie_name,
        token,
        max_age=s.session_ttl_days * 86_400,
        httponly=True,
        secure=s.cookie_secure,
        samesite=s.cookie_samesite,
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.session_cookie_name, path="/", secure=s.cookie_secure, samesite=s.cookie_samesite)


@router.get("/session", response_model=SessionOut)
def get_session(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> SessionOut:
    return session_out(db, ctx)


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> SessionOut:
    old = session_token(request)
    if old:
        auth_service.logout(db, old)  # don't leave the previous session alive
    ctx, token = auth_service.login(db, body.email, body.password, _client_ip(request), request.headers.get("user-agent"))
    _set_cookie(response, token)
    return session_out(db, ctx)


@router.post("/logout", status_code=204)
def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    token = session_token(request)
    if token:
        auth_service.logout(db, token)
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.post("/password", status_code=204)
def change_password(body: ChangePasswordIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> Response:
    auth_service.change_password(db, ctx, body.current_password, body.new_password)
    return Response(status_code=204)
