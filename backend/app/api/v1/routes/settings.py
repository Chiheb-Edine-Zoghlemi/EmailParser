from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models import AppSetting, GmailAccount, SyncState
from app.schemas.settings import AISettingsUpdate, SettingsStatusResponse
from app.services.intelligence.classification import pending_analysis_count
from app.services.jobs import job_runner
from app.services.runtime_settings import get_ai_batch_size

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/status", response_model=SettingsStatusResponse, summary="Read safe local configuration status")
def settings_status(db: Session = Depends(get_db)) -> SettingsStatusResponse:
    job_runner.reconcile_orphaned_jobs(db)
    settings = get_settings()
    pending_analysis = pending_analysis_count(db)
    sync_state = db.get(SyncState, 1)
    resume_available = bool(
        sync_state
        and (
            sync_state.status in {"syncing", "sync_incomplete"}
            or sync_state.full_sync_generation
            or sync_state.incremental_sync_start_history_id
        )
    )
    return SettingsStatusResponse(
        gemini_configured=bool(settings.gemini_api_key),
        gemini_model=settings.gemini_model or None,
        # Cleanup actions are allowed per account now; true when any account allows them.
        gmail_modifications_enabled=db.scalar(select(GmailAccount.id).where(GmailAccount.allow_modifications.is_(True)).limit(1)) is not None,
        email_batch_size=settings.email_batch_size,
        ai_batch_size=get_ai_batch_size(db),
        auto_create_entities=settings.auto_create_entities,
        auto_create_keywords=settings.auto_create_keywords,
        auto_create_document_types=settings.auto_create_document_types,
        auto_create_confidence=settings.auto_create_confidence,
        review_confidence=settings.review_confidence,
        pending_analysis_emails=pending_analysis,
        sync_resume_available=resume_available,
    )


@router.put("/ai", response_model=SettingsStatusResponse, summary="Update local AI analysis settings")
def update_ai_settings(
    request: AISettingsUpdate,
    db: Session = Depends(get_db),
) -> SettingsStatusResponse:
    setting = db.get(AppSetting, "ai_batch_size")
    if setting is None:
        setting = AppSetting(key="ai_batch_size", value=request.ai_batch_size)
        db.add(setting)
    else:
        setting.value = request.ai_batch_size
    db.commit()
    return settings_status(db)
