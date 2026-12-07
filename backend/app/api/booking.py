"""Routes for appointments, availability, cancellation requests and the staff portal."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db import get_db
from app.db.enums import AppointmentStatus, CancellationStatus, UserRole
from app.schemas.booking import (
    AppointmentCreate,
    CancelIn,
    CancellationRequestOut,
    ProfilePatch,
    RescheduleIn,
    RetainIn,
    SlotOut,
    StaffProfileOut,
    StaffScheduleOut,
    StatusIn,
)
from app.schemas.catalog import AppointmentOut
from app.services import booking, cancellations, me
from app.services.auth import AuthContext

FRONT_DESK = (UserRole.OWNER, UserRole.RECEPTIONIST)
IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)]

router = APIRouter()

# ---- appointments ------------------------------------------------------------------------


@router.get("/appointments", response_model=list[AppointmentOut], tags=["appointments"])
def list_appointments(
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: AwareDatetime | None = None,
    status: Annotated[list[AppointmentStatus] | None, Query()] = None,
    staff_id: uuid.UUID | None = None,
    service_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    search: str | None = None,
    sort: Literal["asc", "desc"] = "asc",
    limit: Annotated[int | None, Query(ge=1, le=1000)] = None,
    ctx: AuthContext = Depends(require_roles()),
    db: Session = Depends(get_db),
):
    return booking.list_appointments(
        db, ctx, from_=from_, to=to, status=status, staff_id=staff_id, service_id=service_id,
        customer_id=customer_id, search=search, sort=sort, limit=limit,
    )


@router.get("/appointments/{appointment_id}", response_model=AppointmentOut, tags=["appointments"])
def get_appointment(appointment_id: uuid.UUID, ctx: AuthContext = Depends(require_roles()), db: Session = Depends(get_db)):
    return booking.get_appointment(db, ctx, appointment_id)


@router.get("/availability", response_model=list[SlotOut], tags=["appointments"])
def availability(
    service_id: uuid.UUID,
    date: date,
    staff_id: uuid.UUID | None = None,
    exclude_appointment_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_roles(*FRONT_DESK)),
    db: Session = Depends(get_db),
):
    return booking.availability(db, ctx, service_id, date, staff_id, exclude_appointment_id)


@router.post("/appointments", response_model=AppointmentOut, status_code=201, tags=["appointments"])
def create_appointment(
    body: AppointmentCreate,
    idempotency_key: IdempotencyHeader = None,
    ctx: AuthContext = Depends(require_roles(*FRONT_DESK)),
    db: Session = Depends(get_db),
):
    return booking.create_appointment(db, ctx, body, idempotency_key)


@router.post("/appointments/{appointment_id}/reschedule", response_model=AppointmentOut, tags=["appointments"])
def reschedule(
    appointment_id: uuid.UUID,
    body: RescheduleIn,
    idempotency_key: IdempotencyHeader = None,
    ctx: AuthContext = Depends(require_roles(*FRONT_DESK)),
    db: Session = Depends(get_db),
):
    return booking.reschedule_appointment(db, ctx, appointment_id, body, idempotency_key)


@router.post("/appointments/{appointment_id}/cancel", response_model=AppointmentOut, tags=["appointments"])
def cancel(appointment_id: uuid.UUID, body: CancelIn, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return booking.cancel_appointment(db, ctx, appointment_id, body.reason)


@router.post("/appointments/{appointment_id}/status", response_model=AppointmentOut, tags=["appointments"])
def set_status(appointment_id: uuid.UUID, body: StatusIn, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return booking.set_status(db, ctx, appointment_id, body.status)


# ---- cancellation requests ---------------------------------------------------------------


@router.get("/cancellation-requests", response_model=list[CancellationRequestOut], tags=["cancellations"])
def list_requests(status: CancellationStatus | None = None, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return cancellations.list_requests(db, ctx, status)


@router.post("/cancellation-requests/{request_id}/approve", response_model=CancellationRequestOut, tags=["cancellations"])
def approve(request_id: uuid.UUID, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return cancellations.approve(db, ctx, request_id)


@router.post("/cancellation-requests/{request_id}/retain", response_model=CancellationRequestOut, tags=["cancellations"])
def retain(request_id: uuid.UUID, body: RetainIn, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return cancellations.retain(db, ctx, request_id, body.note)


# ---- staff portal ------------------------------------------------------------------------

STAFF_ONLY = require_roles(UserRole.STAFF)


@router.get("/me/schedule", response_model=StaffScheduleOut, tags=["me"])
def my_schedule(
    from_: Annotated[date, Query(alias="from")], to: date, ctx: AuthContext = Depends(STAFF_ONLY), db: Session = Depends(get_db)
):
    return me.schedule(db, ctx, from_, to)


@router.get("/me/profile", response_model=StaffProfileOut, tags=["me"])
def my_profile(ctx: AuthContext = Depends(STAFF_ONLY), db: Session = Depends(get_db)):
    return me.profile(db, ctx)


@router.patch("/me/profile", response_model=StaffProfileOut, tags=["me"])
def update_my_profile(body: ProfilePatch, ctx: AuthContext = Depends(STAFF_ONLY), db: Session = Depends(get_db)):
    return me.update_profile(db, ctx, body)
