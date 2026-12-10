"""App settings from the environment (shell variables win over backend/.env)."""

import os
from dataclasses import dataclass
from email.utils import formataddr
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env", override=False)


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


# Fast "lite" models first; each has its own free daily quota, so the list multiplies it.
DEFAULT_GEMINI_MODELS = "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.5-flash"


def _mail_from() -> str:
    """MAIL_FROM ("VoxDesk AI <hello@example.com>"), or SMTP_FROM_NAME + SMTP_FROM_EMAIL."""
    if os.environ.get("MAIL_FROM", "").strip():
        return os.environ["MAIL_FROM"].strip()
    email = os.environ.get("SMTP_FROM_EMAIL", "").strip()
    if email:
        return formataddr((os.environ.get("SMTP_FROM_NAME", "").strip() or "VoxDesk AI", email))
    return "VoxDesk AI <no-reply@example.com>"


def _default_tts() -> str:
    """Azure unless only an ElevenLabs key is set, so adding Azure later needs no other change."""
    if not os.environ.get("AZURE_SPEECH_KEY", "").strip() and os.environ.get("ELEVEN_API_KEY", "").strip():
        return "elevenlabs"
    return "azure"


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
    # Billing (provider-neutral). The Pro price is set here only, never by the client.
    # Monthly plan prices and the extra-minute price, in paisa (app/services/payments/plans.py).
    starter_amount_paisa: int
    pro_amount_paisa: int
    professional_amount_paisa: int
    extra_minute_paisa: int
    # What one AI minute costs us (speech, language model, voice, LiveKit), for `usage report`.
    cost_per_minute_paisa: int
    billing_grace_days: int
    renewal_reminder_days: int
    # Manual bank transfer: shown to owners; transfer is off while the title or IBAN/account number is empty.
    bank_account_title: str
    bank_name: str
    bank_iban: str
    bank_account_number: str
    # Safepay (card checkout; recurring once approved). Empty = card payments answer 503.
    safepay_env: str
    safepay_api_key: str
    safepay_secret_key: str
    safepay_webhook_secret: str
    safepay_plan_id: str
    # Email. "console" prints messages (with their links) to the server log; "smtp" sends them.
    mail_backend: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    mail_from: str
    # AI receptionist (LiveKit Agents worker: python -m voice_agent dev). Empty keys = voice off.
    livekit_url: str
    livekit_api_key: str
    livekit_api_secret: str
    voice_agent_name: str
    deepgram_api_key: str
    deepgram_model: str
    deepgram_language: str
    llm_provider: str  # "gemini" (free tier) or "openai"
    google_api_key: str
    gemini_model: str  # one model, or a comma-separated list tried in order
    gemini_thinking: str  # empty = the model's default; MINIMAL / LOW / ... where supported
    openai_api_key: str
    openai_model: str
    tts_provider: str  # "azure" (free F0 tier) or "elevenlabs"
    azure_speech_key: str
    azure_speech_region: str
    azure_voice: str
    eleven_api_key: str
    elevenlabs_model: str
    elevenlabs_voice_id: str

    @property
    def voice_configured(self) -> bool:
        return all((self.livekit_url, self.livekit_api_key, self.livekit_api_secret))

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
        starter_amount_paisa=int(os.environ.get("STARTER_AMOUNT_PAISA", "699900")),  # Rs 6,999, 300 min
        pro_amount_paisa=int(os.environ.get("PRO_AMOUNT_PAISA", "1099900")),  # Rs 10,999, 500 min
        professional_amount_paisa=int(os.environ.get("PROFESSIONAL_AMOUNT_PAISA", "1999900")),  # Rs 19,999, 1000 min
        extra_minute_paisa=int(os.environ.get("EXTRA_MINUTE_PAISA", "2500")),  # Rs 25
        cost_per_minute_paisa=int(os.environ.get("COST_PER_MINUTE_PAISA", "900")),  # about Rs 9
        billing_grace_days=int(os.environ.get("BILLING_GRACE_DAYS", "3")),
        renewal_reminder_days=int(os.environ.get("RENEWAL_REMINDER_DAYS", "5")),
        bank_account_title=os.environ.get("BANK_ACCOUNT_TITLE", "").strip(),
        bank_name=os.environ.get("BANK_NAME", "").strip(),
        bank_iban=os.environ.get("BANK_IBAN", "").strip(),
        bank_account_number=os.environ.get("BANK_ACCOUNT_NUMBER", "").strip(),
        safepay_env=os.environ.get("SAFEPAY_ENV", "sandbox").strip().lower(),
        safepay_api_key=os.environ.get("SAFEPAY_API_KEY", ""),
        safepay_secret_key=os.environ.get("SAFEPAY_SECRET_KEY", ""),
        safepay_webhook_secret=os.environ.get("SAFEPAY_WEBHOOK_SECRET", ""),
        safepay_plan_id=os.environ.get("SAFEPAY_PLAN_ID", ""),
        mail_backend=os.environ.get("MAIL_BACKEND", "console").strip().lower(),
        smtp_host=os.environ.get("SMTP_HOST", "smtp-relay.brevo.com").strip(),
        smtp_port=int(os.environ.get("SMTP_PORT", "587")),
        smtp_user=(os.environ.get("SMTP_USER") or os.environ.get("SMTP_USERNAME") or "").strip(),
        smtp_password=os.environ.get("SMTP_PASSWORD", ""),
        mail_from=_mail_from(),
        livekit_url=os.environ.get("LIVEKIT_URL", "").strip(),
        livekit_api_key=os.environ.get("LIVEKIT_API_KEY", "").strip(),
        livekit_api_secret=os.environ.get("LIVEKIT_API_SECRET", "").strip(),
        voice_agent_name=os.environ.get("VOICE_AGENT_NAME", "voxdesk-receptionist").strip(),
        deepgram_api_key=os.environ.get("DEEPGRAM_API_KEY", "").strip(),
        deepgram_model=os.environ.get("DEEPGRAM_MODEL", "nova-3").strip(),
        deepgram_language=os.environ.get("DEEPGRAM_LANGUAGE", "ur").strip(),
        llm_provider=os.environ.get("LLM_PROVIDER", "gemini").strip().lower(),
        google_api_key=os.environ.get("GOOGLE_API_KEY", "").strip(),
        gemini_model=os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODELS).strip(),
        gemini_thinking=os.environ.get("GEMINI_THINKING", "").strip().upper(),
        openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
        openai_model=os.environ.get("OPENAI_MODEL", "gpt-4.1").strip(),
        tts_provider=(os.environ.get("TTS_PROVIDER") or _default_tts()).strip().lower(),
        azure_speech_key=os.environ.get("AZURE_SPEECH_KEY", "").strip(),
        azure_speech_region=os.environ.get("AZURE_SPEECH_REGION", "").strip(),
        azure_voice=os.environ.get("AZURE_VOICE", "ur-PK-UzmaNeural").strip(),
        eleven_api_key=os.environ.get("ELEVEN_API_KEY", "").strip(),
        elevenlabs_model=os.environ.get("ELEVENLABS_MODEL", "eleven_v4_turbo").strip(),
        elevenlabs_voice_id=os.environ.get("ELEVENLABS_VOICE_ID", "").strip(),
    )
