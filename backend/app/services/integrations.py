"""Third-party integrations. Names and descriptions live here; state lives in business_integrations.

Connecting Google Calendar needs a Google OAuth app (client id/secret, redirect URL) and
the sync worker, which are not built yet. Until then `connect` says so plainly instead of
pretending to connect.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.db.enums import IntegrationStatus
from app.models import BusinessIntegration
from app.schemas.workspace import IntegrationOut
from app.services.auth import AuthContext

PROVIDERS = {
    "google-calendar": ("Google Calendar", "Two-way sync of appointments with each staff member’s calendar."),
}


def _out(provider: str, row: BusinessIntegration | None) -> IntegrationOut:
    name, description = PROVIDERS[provider]
    if row is None:
        return IntegrationOut(id=provider, name=name, description=description, status=IntegrationStatus.DISCONNECTED)
    return IntegrationOut(
        id=provider,
        name=name,
        description=description,
        status=row.status,
        account=row.account_label,
        last_sync_at=row.last_sync_at,
        error=row.last_error,
    )


def _row(db: Session, ctx: AuthContext, provider: str) -> BusinessIntegration | None:
    return db.scalars(
        select(BusinessIntegration).where(BusinessIntegration.business_id == ctx.business_id, BusinessIntegration.provider == provider)
    ).first()


def _check(provider: str) -> None:
    if provider not in PROVIDERS:
        raise not_found("Integration")


def list_integrations(db: Session, ctx: AuthContext) -> list[IntegrationOut]:
    return [_out(p, _row(db, ctx, p)) for p in PROVIDERS]


def connect(db: Session, ctx: AuthContext, provider: str) -> IntegrationOut:
    _check(provider)
    name, _ = PROVIDERS[provider]
    raise ApiError(409, "CONFLICT", f"{name} sign-in isn’t set up on this server yet. Ask your administrator to add the Google OAuth keys.")


def disconnect(db: Session, ctx: AuthContext, provider: str) -> IntegrationOut:
    _check(provider)
    row = _row(db, ctx, provider)
    if row is not None:
        row.status = IntegrationStatus.DISCONNECTED
        row.account_label = row.last_error = None
        row.access_token_enc = row.refresh_token_enc = None  # forget the credentials
        row.token_expires_at = row.last_sync_at = None
        db.commit()
    return _out(provider, row)
