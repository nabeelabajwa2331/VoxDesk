"""FastAPI entrypoint: `uvicorn app.main:app --reload` (from backend/)."""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title="VoxDesk API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,  # the frontend sends cookies (credentials: 'include')
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every route lives under /api: the Vite dev proxy forwards /api/* unchanged.
api = APIRouter(prefix="/api")
api.include_router(health.router)
app.include_router(api)
