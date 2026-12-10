"""What each plan costs and includes, and what extra minutes cost. Prices are set on the
server only (backend/.env); a payment's amount is never taken from the client."""

from app.core.config import get_settings
from app.db.enums import PAID_PLANS, Plan

PLAN_MINUTES: dict[Plan, int] = {Plan.STARTER: 300, Plan.PRO: 500, Plan.PROFESSIONAL: 1000}
PLAN_NAMES: dict[Plan, str] = {Plan.FREE: "Free", Plan.STARTER: "Starter", Plan.PRO: "Pro", Plan.PROFESSIONAL: "Professional"}

TRIAL_MINUTES = 10  # once per business, on sign-up
MIN_EXTRA_MINUTES = 30
MAX_EXTRA_MINUTES = 5000


def plan_price_paisa(plan: Plan) -> int:
    s = get_settings()
    prices = {Plan.STARTER: s.starter_amount_paisa, Plan.PRO: s.pro_amount_paisa, Plan.PROFESSIONAL: s.professional_amount_paisa}
    if plan not in prices:
        raise ValueError(f"{plan} is not a paid plan")
    return prices[plan]


def extra_minutes_price_paisa(minutes: int) -> int:
    return minutes * get_settings().extra_minute_paisa


def rupees_label(paisa: int) -> str:
    return f"Rs {paisa / 100:,.2f}".removesuffix(".00")


def price_label(plan: Plan) -> str:
    return f"{rupees_label(plan_price_paisa(plan))} / month"


def paid_plans() -> tuple[Plan, ...]:
    return PAID_PLANS
