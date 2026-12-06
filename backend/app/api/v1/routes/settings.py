from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models import AppSetting, GmailAccount, SyncState
from app.schemas.settings import AISettingsUpdate, SettingsStatusResponse
from app.services.gmail.accounts import resume_available as resume_available_for
from app.services.intelligence.classification import pending_analysis_count
from app.services.jobs import job_runner
from app.services.runtime_settings import get_ai_batch_size

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/status", response_model=SettingsStatusResponse, summary="Read safe local configuration status")
def settings_status(account_id: int | None = None, db: Session = Depends(get_db)) -> SettingsStatusResponse:
    job_runner.reconcile_orphaned_jobs(db)
    settings = get_settings()
    pending_analysis = pending_analysis_count(db, account_id)
    # Any account (or the chosen one) has an unfinished import to continue.
    states = db.scalars(select(SyncState).where(SyncState.id == account_id) if account_id is not None else select(SyncState))
    resume_available = any(resume_available_for(state) for state in states)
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
    return settings_status(None, db)
