import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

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
from app.services.intelligence.classification import pending_analysis_count
from app.services.jobs import JobAlreadyRunning, job_runner

router = APIRouter(prefix="/gmail", tags=["gmail"])
logger = logging.getLogger(__name__)


def _import_emails(job_id: int, full_resync: bool, continue_sync: bool) -> None:
    """Import only. Analysis is a separate job started from Settings."""
    GmailSyncService().run(job_id, force_full=full_resync, continue_sync=continue_sync)
    with SessionLocal() as db:
        pending = pending_analysis_count(db)
    if pending:
        job_runner.set_progress(job_id, message=f"Import finished. {pending:,} emails are waiting for analysis.")
    else:
        job_runner.set_progress(job_id, message="Import finished. Every email is analyzed.")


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
            lambda job_id: _import_emails(job_id, request.full_resync, request.continue_sync),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)
