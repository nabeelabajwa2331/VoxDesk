from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db import get_db
from app.db.enums import UserRole
from app.schemas.session import BusinessOut, BusinessPatch
from app.services.auth import AuthContext
from app.services.business import business_out, update_business

router = APIRouter(prefix="/business", tags=["business"])


@router.patch("", response_model=BusinessOut)
def patch_business(
    body: BusinessPatch,
    ctx: AuthContext = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> BusinessOut:
    update_business(db, ctx.business, body)
    db.commit()
    db.refresh(ctx.business)
    return business_out(db, ctx.business)
