from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from app.db.enums import Plan, SubscriptionStatus
from app.schemas.common import OMIT_IF_NONE, CamelModel, UtcDateTime


class SubscriptionOut(CamelModel):
    """frontend/src/types/domain.ts Subscription."""

    plan: Plan
    status: SubscriptionStatus
    price_label: str | None = Field(**OMIT_IF_NONE)
    current_period_end: UtcDateTime | None = Field(**OMIT_IF_NONE)
    cancel_at_period_end: bool
    has_billing_account: bool


class _ReturnPath(CamelModel):
    # A path inside the frontend, e.g. /owner/settings. Never a full URL: Stripe redirects
    # the browser here, so accepting any URL would be an open redirect.
    return_path: str = Field(default="/owner/settings", max_length=500)

    @field_validator("return_path")
    @classmethod
    def _relative(cls, v: str) -> str:
        parts = urlsplit(v)
        if not v.startswith("/") or v.startswith("//") or "\\" in v or parts.scheme or parts.netloc:
            raise ValueError("Use a path inside the app, such as /owner/settings.")
        return v


class CheckoutIn(_ReturnPath):
    plan: Literal["PRO"]


class PortalIn(_ReturnPath):
    pass


class RedirectOut(CamelModel):
    url: str
