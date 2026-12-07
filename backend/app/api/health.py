import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.db import check_connection

router = APIRouter(tags=["health"])
log = logging.getLogger(__name__)


@router.get("/health")
def health() -> JSONResponse:
    """Liveness plus a database ping; 503 when PostgreSQL is unreachable."""
    try:
        check_connection()
    except (SQLAlchemyError, RuntimeError):
        log.exception("Database health check failed")
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    return JSONResponse({"status": "ok", "database": "ok"})
