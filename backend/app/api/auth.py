import ipaddress

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_auth, session_token
from app.api.errors import validation
from app.core import mailer, ratelimit
from app.core.config import get_settings
from app.db import get_db
from app.schemas.session import ChangePasswordIn, LoginIn, SessionOut, UserOut
from app.schemas.team import EmailIn, MessageOut, ResetPasswordIn, SignupIn, TokenIn
from app.services import auth as auth_service
from app.services import onboarding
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
    ip = _client_ip(request) or "unknown"
    ratelimit.check(f"login:ip:{ip}", f"login:email:{body.email.strip().lower()}", limit=10, window_seconds=15 * 60)
    old = session_token(request)
    if old:
        auth_service.logout(db, old)  # don't leave the previous session alive
    ctx, token = auth_service.login(db, body.email, body.password, _client_ip(request), request.headers.get("user-agent"))
    _set_cookie(response, token)
    return session_out(db, ctx)


CHECK_EMAIL = "Check your email. If the address can be used, we've sent a link to continue."


def _start_session(request: Request, response: Response, db: Session, ctx: AuthContext, token: str) -> SessionOut:
    old = session_token(request)
    if old:
        auth_service.logout(db, old)
    _set_cookie(response, token)
    return session_out(db, ctx)


@router.post("/signup", response_model=MessageOut, status_code=202)
def signup(body: SignupIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> MessageOut:
    """Create a salon and its owner. The same answer whether or not the email is already
    registered; the email itself says which (confirm link, or "you already have an account")."""
    ip = _client_ip(request) or "unknown"
    ratelimit.check(f"signup:ip:{ip}", limit=5, window_seconds=3600)
    ratelimit.check(f"signup:email:{body.email.strip().lower()}", limit=3, window_seconds=3600)
    try:
        mail = onboarding.signup(
            db, business_name=body.business_name, owner_name=body.name, email=body.email, password=body.password, phone=body.phone
        )
    except onboarding.OnboardingError as exc:
        raise validation("Please fix the highlighted fields.", {exc.field or "email": str(exc)}) from None
    background.add_task(mailer.send, mail)
    return MessageOut(message=CHECK_EMAIL)


@router.post("/resend-verification", response_model=MessageOut, status_code=202)
def resend_verification(body: EmailIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> MessageOut:
    ip = _client_ip(request) or "unknown"
    ratelimit.check(f"resend:ip:{ip}", limit=10, window_seconds=3600)
    ratelimit.check(f"resend:email:{body.email.strip().lower()}", limit=3, window_seconds=3600)
    mail = onboarding.resend_verification(db, body.email)
    if mail is not None:
        background.add_task(mailer.send, mail)
    return MessageOut(message=CHECK_EMAIL)


@router.post("/forgot-password", response_model=MessageOut, status_code=202)
def forgot_password(body: EmailIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> MessageOut:
    """Same answer whether or not the email has an account."""
    ip = _client_ip(request) or "unknown"
    ratelimit.check(f"forgot:ip:{ip}", limit=10, window_seconds=3600)
    ratelimit.check(f"forgot:email:{body.email.strip().lower()}", limit=3, window_seconds=3600)
    mail = onboarding.request_reset(db, body.email)
    if mail is not None:
        background.add_task(mailer.send, mail)
    return MessageOut(message="Check your email. If an account uses this address, we've sent a link to reset the password.")


@router.post("/reset-password", response_model=SessionOut)
def reset_password(body: ResetPasswordIn, request: Request, response: Response, db: Session = Depends(get_db)) -> SessionOut:
    ratelimit.check(f"reset:ip:{_client_ip(request) or 'unknown'}", limit=20, window_seconds=3600)
    try:
        ctx, token = onboarding.reset_password(db, body.token, body.password, _client_ip(request), request.headers.get("user-agent"))
    except onboarding.OnboardingError as exc:
        raise validation("Please fix the highlighted fields.", {"password": str(exc)}) from None
    return _start_session(request, response, db, ctx, token)


@router.post("/verify-email", response_model=SessionOut)
def verify_email(body: TokenIn, request: Request, response: Response, db: Session = Depends(get_db)) -> SessionOut:
    ratelimit.check(f"verify:ip:{_client_ip(request) or 'unknown'}", limit=20, window_seconds=3600)
    ctx, token = onboarding.verify_email(db, body.token, _client_ip(request), request.headers.get("user-agent"))
    return _start_session(request, response, db, ctx, token)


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
