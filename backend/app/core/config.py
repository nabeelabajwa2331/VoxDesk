"""App settings from the environment (shell variables win over backend/.env)."""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env", override=False)


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_env: str
    # Browser origins allowed to call the API with cookies. In local dev the Vite proxy
    # makes requests same-origin, so this matters for deployed frontends.
    cors_origins: list[str]
    session_cookie_name: str
    session_ttl_days: int
    # Secure cookies need HTTPS; on by default outside development.
    cookie_secure: bool
    # "lax" when frontend and API share a site; "none" (with Secure) when they don't.
    cookie_samesite: str
    # Frontend origin that Stripe sends the browser back to after Checkout / the portal.
    app_base_url: str
    # Stripe (billing). Empty means billing is not configured and /billing/* answers 503.
    stripe_secret_key: str
    stripe_webhook_secret: str
    stripe_price_pro: str

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    app_env = os.environ.get("APP_ENV", "development")
    return Settings(
        app_env=app_env,
        cors_origins=_csv(os.environ.get("CORS_ORIGINS", "http://localhost:5173")),
        session_cookie_name=os.environ.get("SESSION_COOKIE_NAME", "voxdesk_session"),
        session_ttl_days=int(os.environ.get("SESSION_TTL_DAYS", "30")),
        cookie_secure=_bool(os.environ.get("COOKIE_SECURE", "false" if app_env == "development" else "true")),
        cookie_samesite=os.environ.get("COOKIE_SAMESITE", "lax").lower(),
        app_base_url=os.environ.get("APP_BASE_URL", "http://localhost:5173").rstrip("/"),
        stripe_secret_key=os.environ.get("STRIPE_SECRET_KEY", ""),
        stripe_webhook_secret=os.environ.get("STRIPE_WEBHOOK_SECRET", ""),
        stripe_price_pro=os.environ.get("STRIPE_PRICE_PRO", ""),
    )
