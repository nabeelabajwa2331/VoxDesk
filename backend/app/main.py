"""FastAPI entrypoint: `uvicorn app.main:app --reload` (from backend/)."""

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import auth, billing, booking, business, catalog, health, team, workspace
from app.api.errors import install_error_handlers
from app.core.config import get_settings
from app.services.billing import check_setup as check_billing_setup

settings = get_settings()
check_billing_setup()

app = FastAPI(title="VoxDesk API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
install_error_handlers(app)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def reject_foreign_origins(request: Request, call_next):
    """CSRF guard for cookie auth: a state-changing request from a browser must come from
    an allowed origin (or this API's own origin). Requests without Origin (curl, server
    to server, webhooks) are not browser-driven and pass through."""
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin:
        own = f"{request.url.scheme}://{request.url.netloc}"
        if origin != own and origin not in settings.cors_origins:
            return JSONResponse({"code": "FORBIDDEN", "message": "Request origin not allowed."}, status_code=403)
    return await call_next(request)


# Added after the origin guard so CORS is the outer layer and answers preflights first.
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
api.include_router(auth.router)
api.include_router(business.router)
api.include_router(catalog.router)
api.include_router(booking.router)
api.include_router(workspace.router)
api.include_router(billing.router)
api.include_router(team.router)
api.include_router(team.invitations)
app.include_router(api)
