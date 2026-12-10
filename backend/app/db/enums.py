"""PostgreSQL enum types. Values match frontend/src/types/domain.ts exactly."""

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


class UserRole(StrEnum):
    OWNER = "OWNER"
    RECEPTIONIST = "RECEPTIONIST"
    STAFF = "STAFF"


class AppointmentStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


class BookingSource(StrEnum):
    AI_CALL = "AI_CALL"
    RECEPTION = "RECEPTION"
    ONLINE = "ONLINE"
    OWNER = "OWNER"


class CancellationStatus(StrEnum):
    OPEN = "OPEN"
    APPROVED = "APPROVED"
    RETAINED = "RETAINED"


class Plan(StrEnum):
    FREE = "FREE"
    STARTER = "STARTER"  # 300 AI minutes a month
    PRO = "PRO"  # 500
    PROFESSIONAL = "PROFESSIONAL"  # 1000


PAID_PLANS = (Plan.STARTER, Plan.PRO, Plan.PROFESSIONAL)


class SubscriptionStatus(StrEnum):
    NONE = "NONE"
    ACTIVE = "ACTIVE"
    TRIALING = "TRIALING"
    PAST_DUE = "PAST_DUE"
    CANCELED = "CANCELED"
    INCOMPLETE = "INCOMPLETE"


class IntegrationStatus(StrEnum):
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    ERROR = "ERROR"


class NotifyChannel(StrEnum):
    EMAIL = "EMAIL"
    WHATSAPP = "WHATSAPP"
    SMS = "SMS"


class DateFormat(StrEnum):
    MEDIUM = "medium"
    DMY = "dmy"
    ISO = "iso"


class ActivityKind(StrEnum):
    BOOKED = "BOOKED"
    CANCELLED = "CANCELLED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    RESCHEDULED = "RESCHEDULED"
    TRANSFERRED = "TRANSFERRED"
    ANSWERED = "ANSWERED"
    CONFIRMED = "CONFIRMED"


class ActivityActor(StrEnum):
    AI = "AI"
    RECEPTION = "RECEPTION"
    OWNER = "OWNER"
    ONLINE = "ONLINE"
    STAFF = "STAFF"
    SYSTEM = "SYSTEM"


class AfterHoursMode(StrEnum):
    TAKE_MESSAGE = "TAKE_MESSAGE"
    BOOK_ONLY = "BOOK_ONLY"


class PaymentMethod(StrEnum):
    SAFEPAY_CARD = "SAFEPAY_CARD"  # one month, paid once on Safepay checkout
    SAFEPAY_RECURRING = "SAFEPAY_RECURRING"  # Safepay subscription (auto-renew)
    BANK_TRANSFER = "BANK_TRANSFER"  # verified by the platform admin


class PaymentStatus(StrEnum):
    CREATED = "CREATED"  # checkout started, not paid yet
    PENDING_REVIEW = "PENDING_REVIEW"  # bank transfer waiting for the admin
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"  # the admin could not match the bank transfer
    EXPIRED = "EXPIRED"  # checkout abandoned


class PaymentPurpose(StrEnum):
    PLAN = "PLAN"  # one month of a plan
    MINUTES = "MINUTES"  # extra AI minutes, kept until used


class MinuteGrantKind(StrEnum):
    TRIAL = "TRIAL"  # once per business, on sign-up
    PURCHASE = "PURCHASE"  # extra minutes paid for
    ADJUSTMENT = "ADJUSTMENT"  # given or taken back by the platform admin


class CallMode(StrEnum):
    BROWSER_TEST = "BROWSER_TEST"  # owner talking to the AI from the Receptionist page
    PHONE = "PHONE"


class CallOutcome(StrEnum):
    IN_PROGRESS = "IN_PROGRESS"
    BOOKED = "BOOKED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    MESSAGE = "MESSAGE"
    TRANSFER_REQUESTED = "TRANSFER_REQUESTED"
    INFO = "INFO"  # questions answered, nothing changed
    ABANDONED = "ABANDONED"  # nothing said / connection lost


def _pg_enum(cls: type[StrEnum], name: str) -> SAEnum:
    # Store the enum *values* (e.g. 'medium'), not the Python member names.
    return SAEnum(cls, name=name, values_callable=lambda e: [m.value for m in e])


# One shared type object per PG enum, so a type used by several tables is defined once.
user_role = _pg_enum(UserRole, "user_role")
appointment_status = _pg_enum(AppointmentStatus, "appointment_status")
booking_source = _pg_enum(BookingSource, "booking_source")
cancellation_status = _pg_enum(CancellationStatus, "cancellation_status")
plan = _pg_enum(Plan, "plan")
subscription_status = _pg_enum(SubscriptionStatus, "subscription_status")
integration_status = _pg_enum(IntegrationStatus, "integration_status")
notify_channel = _pg_enum(NotifyChannel, "notify_channel")
date_format = _pg_enum(DateFormat, "date_format")
activity_kind = _pg_enum(ActivityKind, "activity_kind")
activity_actor = _pg_enum(ActivityActor, "activity_actor")
after_hours_mode = _pg_enum(AfterHoursMode, "after_hours_mode")
payment_method = _pg_enum(PaymentMethod, "payment_method")
payment_status = _pg_enum(PaymentStatus, "payment_status")
payment_purpose = _pg_enum(PaymentPurpose, "payment_purpose")
minute_grant_kind = _pg_enum(MinuteGrantKind, "minute_grant_kind")
call_mode = _pg_enum(CallMode, "call_mode")
call_outcome = _pg_enum(CallOutcome, "call_outcome")
