import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.api.v1.router import api_router
from app.core.config import PROJECT_ROOT, get_settings
from app.core.logging_config import configure_logging

settings = get_settings()
configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_migrate:
        # A deleted or new database gets its tables before the first request.
        from app.database.migrate import upgrade_database

        upgrade_database()
    yield


app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    description="Local-first email intelligence API for Gmail sync, classification, knowledge review, and archive search.",
    version="0.1.0",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    docs_url=f"{settings.api_prefix}/docs",
    redoc_url=f"{settings.api_prefix}/redoc",
)

CLIENT_HEADER = "X-MailPilot-Client"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def require_client_header(request: Request, call_next):
    """Reject state-changing API calls that do not come from the MailPilot UI.

    Browsers only let another site send a custom header after a CORS preflight,
    which fails for origins outside CORS_ORIGINS. A plain form post or a
    bodiless fetch from a malicious page therefore cannot start sync, analysis,
    or Gmail changes.
    """
    if (
        request.method not in SAFE_METHODS
        and request.url.path.startswith(settings.api_prefix)
        and request.headers.get(CLIENT_HEADER) != "1"
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": f"Missing the {CLIENT_HEADER} header. Use the MailPilot UI or send '{CLIENT_HEADER}: 1'."},
        )
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", CLIENT_HEADER],
)
# Added last so it runs first: an unknown Host header never reaches the API.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

app.include_router(api_router, prefix=settings.api_prefix)

logger = logging.getLogger(__name__)
frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if settings.serve_frontend and not (frontend_dist / "index.html").is_file():
    logger.warning(
        "Frontend build not found at %s; serving the API only. Run 'npm run build' and restart to serve the UI.",
        frontend_dist,
    )
elif settings.serve_frontend:
    logger.info("Serving frontend build from %s", frontend_dist)

    @app.get("/{path:path}", include_in_schema=False)
    def frontend_fallback(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        requested_file = (frontend_dist / path).resolve()
        if requested_file.is_file() and frontend_dist.resolve() in requested_file.parents:
            return FileResponse(requested_file)
        return FileResponse(frontend_dist / "index.html")
