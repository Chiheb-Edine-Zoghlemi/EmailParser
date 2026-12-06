import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models import GmailAccount, SyncState
from app.schemas.dashboard import GmailStatusResponse, JobStartResponse, StartSyncRequest
from app.services.cleanup.actions import run_rules
from app.services.cleanup.recommendations import scan_archive_promotions
from app.services.gmail.accounts import connect_account
from app.services.gmail.auth import credentials_file, has_saved_token, token_path_for
from app.services.gmail.sync import GmailSyncService
from app.services.intelligence.classification import pending_analysis_count
from app.services.jobs import JobAlreadyRunning, JobPaused, job_runner

router = APIRouter(prefix="/gmail", tags=["gmail"])
logger = logging.getLogger(__name__)


def _import_emails(job_id: int, account_ids: list[int], full_resync: bool, continue_sync: bool) -> None:
    """Import only, one account after another. Analysis is a separate job."""
    failures: list[str] = []
    for index, account_id in enumerate(account_ids):
        if index:
            job_runner.check_pause(job_id)
        with SessionLocal() as db:
            email = db.get(GmailAccount, account_id).email
        if len(account_ids) > 1:
            job_runner.set_progress(job_id, message=f"Importing {email} ({index + 1} of {len(account_ids)})")
        try:
            GmailSyncService(account_id=account_id).run(job_id, force_full=full_resync, continue_sync=continue_sync)
            _run_cleanup_rules(job_id, account_id)
        except Exception as exc:
            if len(account_ids) == 1 or isinstance(exc, JobPaused):
                raise
            logger.exception("Import failed for account %s", account_id)
            failures.append(f"{email}: {str(exc)[:160]}")
    with SessionLocal() as db:
        scan_archive_promotions(db, account_ids)
        pending = pending_analysis_count(db)
    message = f"Import finished. {pending:,} emails are waiting for analysis." if pending else "Import finished. Every email is analyzed."
    if failures:
        raise RuntimeError(f"{message} Some accounts failed: " + "; ".join(failures))
    job_runner.set_progress(job_id, message=message)


def _run_cleanup_rules(job_id: int, account_id: int) -> None:
    """Apply the account's \"always do this\" cleanup rules; never fails the import."""
    with SessionLocal() as db:
        account = db.get(GmailAccount, account_id)
        if account is None or not account.allow_modifications:
            return
        try:
            applied = run_rules(db, account_id)
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("Cleanup rules failed for account %s", account_id)
            job_runner.set_progress(job_id, message=f"Imported; cleanup rules need a retry: {str(exc)[:160]}")
            return
    if applied:
        job_runner.set_progress(job_id, message=f"Cleanup rules handled {applied:,} emails for {account.email}")


@router.get("/status", response_model=GmailStatusResponse, summary="Read whether any Gmail account is connected")
def gmail_status() -> GmailStatusResponse:
    with SessionLocal() as db:
        accounts = list(db.scalars(select(GmailAccount).order_by(GmailAccount.id)))
        states = [db.get(SyncState, account.id) for account in accounts]
        synced = [state.last_successful_sync_at for state in states if state and state.last_successful_sync_at]
        first_state = states[0] if states else None
        return GmailStatusResponse(
            connected=any(token_path_for(account).is_file() for account in accounts),
            credentials_configured=credentials_file().is_file(),
            account_email=", ".join(account.email for account in accounts) or None,
            status=first_state.status if first_state else "disconnected",
            last_successful_sync_at=max(synced) if synced else None,
        )


@router.post(
    "/connect",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Sign in with Google in the local browser to add (or reconnect) an account",
)
def connect_gmail() -> JobStartResponse:
    if not credentials_file().is_file():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Google Desktop OAuth credentials are missing. Place the client JSON at {credentials_file()}.",
        )
    try:
        job = job_runner.start("gmail_oauth", connect_account)
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)


@router.post(
    "/sync",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Import emails for one account, or every account when account_id is empty",
)
def sync_gmail(request: StartSyncRequest) -> JobStartResponse:
    if not has_saved_token():
        raise HTTPException(status_code=409, detail="Connect a Gmail account before importing.")
    if request.full_resync and request.continue_sync:
        raise HTTPException(status_code=422, detail="Choose either Full refresh or Continue import.")
    with SessionLocal() as db:
        if request.account_id is not None:
            account = db.get(GmailAccount, request.account_id)
            if account is None:
                raise HTTPException(status_code=404, detail="Account not found")
            if not token_path_for(account).is_file():
                raise HTTPException(status_code=409, detail=f"{account.email} is not signed in. Reconnect it first.")
            account_ids = [account.id]
        else:
            account_ids = [account.id for account in db.scalars(select(GmailAccount).order_by(GmailAccount.id)) if token_path_for(account).is_file()]
    job_type = "gmail_full_sync" if request.full_resync else "gmail_sync_continue" if request.continue_sync else "gmail_sync"
    try:
        job = job_runner.start(
            job_type,
            lambda job_id: _import_emails(job_id, account_ids, request.full_resync, request.continue_sync),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)
