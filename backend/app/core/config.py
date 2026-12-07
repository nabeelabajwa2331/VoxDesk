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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        app_env=os.environ.get("APP_ENV", "development"),
        cors_origins=_csv(os.environ.get("CORS_ORIGINS", "http://localhost:5173")),
    )
