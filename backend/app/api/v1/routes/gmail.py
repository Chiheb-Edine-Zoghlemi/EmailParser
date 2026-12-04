import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models import SyncState
from app.schemas.dashboard import GmailStatusResponse, JobStartResponse, StartSyncRequest
from app.services.gmail.auth import (
    authenticate_interactively,
    credentials_file,
    gmail_client,
    has_saved_token,
)
from app.services.gmail.sync import GmailSyncService
from app.services.intelligence.classification import classify_pending_emails
from app.services.jobs import JobAlreadyRunning, job_runner
from app.services.knowledge.organizer import organize_new_labels

router = APIRouter(prefix="/gmail", tags=["gmail"])
logger = logging.getLogger(__name__)


def _sync_and_analyze(job_id: int, full_resync: bool, continue_sync: bool) -> None:
    settings = get_settings()
    analysis_enabled = bool(settings.gemini_api_key and settings.gemini_model)

    def analyze_imported_batch(gmail_ids: set[str]) -> None:
        if not analysis_enabled:
            return
        try:
            classify_pending_emails(job_id, append_progress=True, gmail_ids=gmail_ids)
        except Exception as exc:
            logger.exception("Could not analyze a newly imported Gmail batch")
            job_runner.set_progress(
                job_id,
                total_delta=len(gmail_ids),
                failed_delta=len(gmail_ids),
                message=f"Imported batch saved; analysis will need retry: {str(exc)[:220]}",
            )

    sync_error = None
    try:
        GmailSyncService().run(
            job_id,
            force_full=full_resync,
            continue_sync=continue_sync,
            on_batch_complete=analyze_imported_batch,
        )
    except Exception as exc:
        sync_error = exc

    if analysis_enabled:
        try:
            classify_pending_emails(job_id, append_progress=True)
        except Exception:
            if sync_error is None:
                raise
            # Preserve the sync error as the job result, but try to analyze any
            # messages already committed before the sync interruption.
            logger.exception("Could not analyze imported emails after the sync interruption")
        # Place newly extracted labels into the Knowledge Center's groups.
        organize_new_labels(job_id)
    elif sync_error is None:
        job_runner.set_progress(job_id, message="Sync finished. Configure Gemini to analyze newly imported emails.")

    if sync_error is not None:
        raise sync_error


def _sync_state(db: Session) -> SyncState | None:
    return db.get(SyncState, 1)


def _connect_worker(_job_id: int) -> None:
    authenticate_interactively()
    gmail = gmail_client()
    profile = gmail.users().getProfile(userId="me").execute()
    with SessionLocal() as db:
        state = db.get(SyncState, 1) or SyncState(id=1)
        state.account_email = profile.get("emailAddress")
        state.history_id = str(profile.get("historyId") or "") or state.history_id
        state.status = "connected"
        db.add(state)
        db.commit()


@router.get("/status", response_model=GmailStatusResponse, summary="Read local Gmail connection status")
def gmail_status() -> GmailStatusResponse:
    with SessionLocal() as db:
        state = _sync_state(db)
        return GmailStatusResponse(
            connected=has_saved_token(),
            credentials_configured=credentials_file().is_file(),
            account_email=state.account_email if state else None,
            status=state.status if state else "disconnected",
            last_successful_sync_at=state.last_successful_sync_at if state else None,
        )


@router.post(
    "/connect",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start Google OAuth in the local browser",
)
def connect_gmail() -> JobStartResponse:
    if not credentials_file().is_file():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Google Desktop OAuth credentials are missing. Place the client JSON at {credentials_file()}.",
        )
    try:
        job = job_runner.start("gmail_oauth", _connect_worker)
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)


@router.post(
    "/sync",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start or resume Gmail synchronization",
)
def sync_gmail(request: StartSyncRequest) -> JobStartResponse:
    if not has_saved_token():
        raise HTTPException(status_code=409, detail="Connect a Gmail account before starting synchronization.")
    try:
        if request.full_resync and request.continue_sync:
            raise HTTPException(status_code=422, detail="Choose either Full refresh or Continue sync.")
        job_type = "gmail_full_sync" if request.full_resync else "gmail_sync_continue" if request.continue_sync else "gmail_sync"
        job = job_runner.start(
            job_type,
            lambda job_id: _sync_and_analyze(job_id, request.full_resync, request.continue_sync),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)
