"""Request dependencies: the signed-in context and role checks.

Every tenant endpoint takes `ctx: AuthContext = Depends(require_roles(...))` and filters
its queries on `ctx.business_id`. The client never sends a business id.
"""

from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.api.errors import forbidden, unauthenticated
from app.core.config import get_settings
from app.db import get_db
from app.db.enums import UserRole
from app.services.auth import AuthContext, resolve_session


def session_token(request: Request) -> str | None:
    return request.cookies.get(get_settings().session_cookie_name)


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    token = session_token(request)
    ctx = resolve_session(db, token) if token else None
    if ctx is None:
        raise unauthenticated()
    return ctx


def require_roles(*roles: UserRole) -> Callable[..., AuthContext]:
    """Allow only these roles; with no roles, any signed-in member."""

    def dependency(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
        if roles and ctx.role not in roles:
            raise forbidden()
        return ctx

    return dependency
