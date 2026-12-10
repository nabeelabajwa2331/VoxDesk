"""Services (what can be booked) and which staff offer them. Editing needs the Pro plan."""

import uuid
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Service, Staff, StaffService
from app.schemas.catalog import ServiceCreate, ServiceOut, ServicePatch
from app.services.auth import AuthContext
from app.services.business import require_paid
from app.services.common import check_ids_owned, get_owned

PRO_MESSAGE = "Services and pricing need a paid plan."
NAME_TAKEN = "A service with this name already exists."


def _name_conflict() -> ApiError:
    return ApiError(409, "CONFLICT", NAME_TAKEN, {"name": NAME_TAKEN})


def _check_name_free(db: Session, business_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None) -> None:
    stmt = select(Service.id).where(Service.business_id == business_id, func.lower(Service.name) == name.lower())
    if exclude_id:
        stmt = stmt.where(Service.id != exclude_id)
    if db.scalars(stmt).first():
        raise _name_conflict()


def _set_service_staff(db: Session, business_id: uuid.UUID, service_id: uuid.UUID, staff_ids: list[uuid.UUID]) -> None:
    staff_ids = check_ids_owned(db, Staff, staff_ids, business_id, "staffIds", "staff member")
    db.execute(delete(StaffService).where(StaffService.service_id == service_id))
    db.add_all(StaffService(business_id=business_id, staff_id=s, service_id=service_id) for s in staff_ids)


def services_out(db: Session, services: list[Service]) -> list[ServiceOut]:
    ids = [s.id for s in services]
    staff: dict[uuid.UUID, list[uuid.UUID]] = {i: [] for i in ids}
    if ids:
        for service_id, staff_id in db.execute(
            select(StaffService.service_id, StaffService.staff_id).where(StaffService.service_id.in_(ids))
        ):
            staff[service_id].append(staff_id)
    return [
        ServiceOut(
            id=s.id,
            business_id=s.business_id,
            name=s.name,
            description=s.description,
            duration_min=s.duration_min,
            price=float(s.price),
            staff_ids=staff[s.id],
            active=s.is_active,
        )
        for s in services
    ]


def list_services(db: Session, ctx: AuthContext) -> list[ServiceOut]:
    rows = db.scalars(select(Service).where(Service.business_id == ctx.business_id).order_by(Service.created_at, Service.name)).all()
    return services_out(db, list(rows))


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:  # lost a race on the unique name
        db.rollback()
        raise _name_conflict() from None


def create_service(db: Session, ctx: AuthContext, body: ServiceCreate) -> ServiceOut:
    require_paid(db, ctx.business_id, PRO_MESSAGE)
    _check_name_free(db, ctx.business_id, body.name)
    service = Service(
        business_id=ctx.business_id,
        name=body.name,
        description=body.description.strip(),
        duration_min=body.duration_min,
        price=Decimal(str(body.price)),
        is_active=body.active,
    )
    db.add(service)
    db.flush()
    _set_service_staff(db, ctx.business_id, service.id, body.staff_ids)
    _commit(db)
    return services_out(db, [service])[0]


def update_service(db: Session, ctx: AuthContext, service_id: uuid.UUID, body: ServicePatch) -> ServiceOut:
    require_paid(db, ctx.business_id, PRO_MESSAGE)
    service = get_owned(db, Service, service_id, ctx.business_id, "Service")
    sent = body.model_fields_set
    if "name" in sent and body.name is not None:
        _check_name_free(db, ctx.business_id, body.name, exclude_id=service.id)
        service.name = body.name
    if "description" in sent and body.description is not None:
        service.description = body.description.strip()
    if "duration_min" in sent and body.duration_min is not None:
        service.duration_min = body.duration_min  # existing appointments keep their own times
    if "price" in sent and body.price is not None:
        service.price = Decimal(str(body.price))  # existing appointments keep their price snapshot
    if "active" in sent and body.active is not None:
        service.is_active = body.active
    if "staff_ids" in sent and body.staff_ids is not None:
        _set_service_staff(db, ctx.business_id, service.id, body.staff_ids)
    _commit(db)
    return services_out(db, [service])[0]
