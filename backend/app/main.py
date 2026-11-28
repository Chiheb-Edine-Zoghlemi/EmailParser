from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.v1.router import api_router
from app.core.config import PROJECT_ROOT, get_settings
from app.core.logging_config import configure_logging

settings = get_settings()
configure_logging()

app = FastAPI(
    title=settings.app_name,
    description="Local-first email intelligence API for Gmail sync, classification, knowledge review, and archive search.",
    version="0.1.0",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    docs_url=f"{settings.api_prefix}/docs",
    redoc_url=f"{settings.api_prefix}/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(api_router, prefix=settings.api_prefix)

frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if settings.serve_frontend and (frontend_dist / "index.html").is_file():
    @app.get("/{path:path}", include_in_schema=False)
    def frontend_fallback(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        requested_file = (frontend_dist / path).resolve()
        if requested_file.is_file() and frontend_dist.resolve() in requested_file.parents:
            return FileResponse(requested_file)
        return FileResponse(frontend_dist / "index.html")
