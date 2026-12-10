"""Importing this package registers every table on Base.metadata (used by Alembic)."""

from app.db.base import Base
from app.models.appointments import Appointment, CancellationRequest, IdempotencyKey
from app.models.billing import BusinessIntegration, StripeEvent, Subscription
from app.models.calls import Call, MinuteGrant
from app.models.customers import Customer
from app.models.feed import ActivityEvent, Notification
from app.models.identity import BusinessMembership, EmailToken, NotificationPreference, StaffInvitation, User, UserSession
from app.models.payments import BillingAuditLog, Payment, PaymentEvent
from app.models.receptionist import ReceptionistConfig, ReceptionistFaq
from app.models.staff import Service, Staff, StaffBreak, StaffService, StaffTimeOff, StaffWorkingHours
from app.models.tenancy import Business, BusinessHours

__all__ = [
    "Base",
    "ActivityEvent",
    "Appointment",
    "BillingAuditLog",
    "Business",
    "BusinessHours",
    "BusinessIntegration",
    "BusinessMembership",
    "Call",
    "CancellationRequest",
    "Customer",
    "EmailToken",
    "IdempotencyKey",
    "MinuteGrant",
    "Notification",
    "NotificationPreference",
    "Payment",
    "PaymentEvent",
    "ReceptionistConfig",
    "ReceptionistFaq",
    "Service",
    "Staff",
    "StaffBreak",
    "StaffInvitation",
    "StaffService",
    "StaffTimeOff",
    "StaffWorkingHours",
    "StripeEvent",
    "Subscription",
    "User",
    "UserSession",
]
