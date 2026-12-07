"""Routes for staff, services and customers (frontend api: staff.*, services.*, customers.*)."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db import get_db
from app.db.enums import UserRole
from app.schemas.catalog import (
    AppointmentOut,
    CustomerCreate,
    CustomerOut,
    CustomerPatch,
    ServiceCreate,
    ServiceOut,
    ServicePatch,
    StaffCreate,
    StaffOut,
    StaffPatch,
)
from app.services import catalog, customers, staff
from app.services.auth import AuthContext

OWNER = (UserRole.OWNER,)
FRONT_DESK = (UserRole.OWNER, UserRole.RECEPTIONIST)

router = APIRouter()

# ---- staff -------------------------------------------------------------------------------


@router.get("/staff", response_model=list[StaffOut], tags=["staff"])
def list_staff(ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return staff.list_staff(db, ctx)


@router.post("/staff", response_model=StaffOut, status_code=201, tags=["staff"])
def create_staff(body: StaffCreate, ctx: AuthContext = Depends(require_roles(*OWNER)), db: Session = Depends(get_db)):
    return staff.create_staff(db, ctx, body)


@router.patch("/staff/{staff_id}", response_model=StaffOut, tags=["staff"])
def update_staff(staff_id: uuid.UUID, body: StaffPatch, ctx: AuthContext = Depends(require_roles(*OWNER)), db: Session = Depends(get_db)):
    return staff.update_staff(db, ctx, staff_id, body)


@router.post("/staff/{staff_id}/activate", response_model=StaffOut, tags=["staff"])
def activate_staff(staff_id: uuid.UUID, ctx: AuthContext = Depends(require_roles(*OWNER)), db: Session = Depends(get_db)):
    return staff.set_staff_active(db, ctx, staff_id, True)


@router.post("/staff/{staff_id}/deactivate", response_model=StaffOut, tags=["staff"])
def deactivate_staff(staff_id: uuid.UUID, ctx: AuthContext = Depends(require_roles(*OWNER)), db: Session = Depends(get_db)):
    return staff.set_staff_active(db, ctx, staff_id, False)


# ---- services ----------------------------------------------------------------------------


@router.get("/services", response_model=list[ServiceOut], tags=["services"])
def list_services(ctx: AuthContext = Depends(require_roles()), db: Session = Depends(get_db)):
    return catalog.list_services(db, ctx)


@router.post("/services", response_model=ServiceOut, status_code=201, tags=["services"])
def create_service(body: ServiceCreate, ctx: AuthContext = Depends(require_roles(*OWNER)), db: Session = Depends(get_db)):
    return catalog.create_service(db, ctx, body)


@router.patch("/services/{service_id}", response_model=ServiceOut, tags=["services"])
def update_service(service_id: uuid.UUID, body: ServicePatch, ctx: AuthContext = Depends(require_roles(*OWNER)), db: Session = Depends(get_db)):
    return catalog.update_service(db, ctx, service_id, body)


# ---- customers ---------------------------------------------------------------------------


@router.get("/customers", response_model=list[CustomerOut], tags=["customers"])
def list_customers(search: str | None = None, ctx: AuthContext = Depends(require_roles()), db: Session = Depends(get_db)):
    return customers.list_customers(db, ctx, search)


@router.get("/customers/{customer_id}", response_model=CustomerOut, tags=["customers"])
def get_customer(customer_id: uuid.UUID, ctx: AuthContext = Depends(require_roles()), db: Session = Depends(get_db)):
    return customers.get_customer(db, ctx, customer_id)


@router.get("/customers/{customer_id}/appointments", response_model=list[AppointmentOut], tags=["customers"])
def customer_history(customer_id: uuid.UUID, ctx: AuthContext = Depends(require_roles()), db: Session = Depends(get_db)):
    return customers.customer_history(db, ctx, customer_id)


@router.post("/customers", response_model=CustomerOut, status_code=201, tags=["customers"])
def create_customer(body: CustomerCreate, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return customers.create_customer(db, ctx, body)


@router.patch("/customers/{customer_id}", response_model=CustomerOut, tags=["customers"])
def update_customer(customer_id: uuid.UUID, body: CustomerPatch, ctx: AuthContext = Depends(require_roles(*FRONT_DESK)), db: Session = Depends(get_db)):
    return customers.update_customer(db, ctx, customer_id, body)
