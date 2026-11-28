from typing import Literal

from fastapi import APIRouter, Body, HTTPException, status
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models import Email
from app.schemas.ai import StartClassificationRequest
from app.schemas.dashboard import JobStartResponse
from app.services.ai.gemini import GeminiConfigurationError
from app.services.intelligence.classification import classify_pending_emails
from app.services.intelligence.field_reanalysis import run_field_reanalysis
from app.services.jobs import JobAlreadyRunning, job_runner

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post(
    "/classify",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start background classification for unprocessed local messages",
)
def classify_pending(request: StartClassificationRequest = Body(default=StartClassificationRequest())) -> JobStartResponse:
    settings = get_settings()
    if not settings.gemini_api_key or not settings.gemini_model:
        raise HTTPException(status_code=409, detail="Configure GEMINI_API_KEY and GEMINI_MODEL in the backend environment first.")

    def run_classification(job_id: int) -> None:
        if request.full_reprocess:
            with SessionLocal() as db:
                total = int(db.scalar(select(func.count(Email.id)).where(Email.content_hash.is_not(None))) or 0)
                db.execute(
                    update(Email)
                    .where(Email.content_hash.is_not(None))
                    .values(ai_processed_hash=None)
                )
                db.commit()
            job_runner.set_progress(job_id, total_items=total, message=f"Queued full reanalysis for {total:,} emails")
        classify_pending_emails(job_id)

    try:
        job = job_runner.start("ai_classification", run_classification)
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)


@router.post(
    "/resync/{scope}",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reanalyze one classification field across the local archive",
)
def resync_field(scope: Literal["categories", "keywords", "documents"]) -> JobStartResponse:
    settings = get_settings()
    if not settings.gemini_api_key or not settings.gemini_model:
        raise HTTPException(status_code=409, detail="Configure GEMINI_API_KEY and GEMINI_MODEL in the backend environment first.")
    try:
        job = job_runner.start(
            f"ai_resync_{scope}",
            lambda job_id: run_field_reanalysis(job_id, scope),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)
