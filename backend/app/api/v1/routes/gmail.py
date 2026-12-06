import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from googleapiclient.errors import HttpError
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models import GmailAccount, SyncState
from app.schemas.dashboard import GmailStatusResponse, JobStartResponse, StartSyncRequest
from app.services.cleanup.actions import run_rules
from app.services.cleanup.recommendations import scan_archive_promotions
from app.services.gmail.accounts import connect_account
from app.services.gmail.auth import GmailAuthenticationError, credentials_file, has_saved_token, token_path_for
from app.services.gmail.sync import GmailRateLimitError, GmailSyncService
from app.services.intelligence.classification import pending_analysis_count
from app.services.jobs import JobAlreadyRunning, JobPaused, job_runner

router = APIRouter(prefix="/gmail", tags=["gmail"])
logger = logging.getLogger(__name__)


def describe_import_error(exc: Exception) -> str:
    """Turn an import failure into a sentence that says what to do."""
    text = str(exc)
    if isinstance(exc, (GmailAuthenticationError, GmailRateLimitError)):
        return text
    if isinstance(exc, HttpError):
        status_code = getattr(exc.resp, "status", None)
        if status_code == 401:
            return "Google rejected this account's sign-in. Reconnect it in Settings."
        if status_code == 403 and ("accessNotConfigured" in text or "has not been used" in text or "is disabled" in text):
            return ("The Gmail API is not enabled in your Google Cloud project. Enable it under APIs & Services > Library > "
                    "Gmail API, wait a minute, and import again.")
        if status_code == 403:
            return ("Google refused access to this mailbox (403). Reconnect the account; if it keeps failing, make sure it "
                    "is a test user of your Google Cloud app.")
        return f"Gmail returned an error ({status_code}). Your progress is saved; try Continue in a few minutes."
    if "invalid_grant" in text:
        return ("This account's sign-in expired or was revoked. Google ends test-user sign-ins after 7 days; reconnect it, "
                "or publish the app in Google Cloud to stop this.")
    return text[:300] or type(exc).__name__


def _summary(counts: dict[str, int]) -> str:
    parts = [f"{counts['new']:,} new" if counts["new"] else "no new emails"]
    if counts["updated"]:
        parts.append(f"{counts['updated']:,} updated")
    if counts["removed"]:
        parts.append(f"{counts['removed']:,} removed")
    if counts["failed"]:
        parts.append(f"{counts['failed']:,} to retry")
    return ", ".join(parts)


def _record_result(account_id: int, *, result: str | None, error: str | None) -> None:
    with SessionLocal() as db:
        state = db.get(SyncState, account_id) or SyncState(id=account_id, status="connected")
        state.last_attempt_at = datetime.now(UTC)
        state.last_result = result
        state.last_error = error
        db.add(state)
        db.commit()


def _import_emails(job_id: int, account_ids: list[int], full_resync: bool, continue_sync: bool) -> None:
    """Import only, one account after another. Analysis is a separate job.

    Each account's outcome is saved on its SyncState, so Settings can show what
    happened per account. One failing account does not stop the others.
    """
    results: list[tuple[str, dict[str, int] | None, str | None]] = []
    for index, account_id in enumerate(account_ids):
        if index:
            job_runner.check_pause(job_id)
        with SessionLocal() as db:
            email = db.get(GmailAccount, account_id).email
        position = f" ({index + 1} of {len(account_ids)})" if len(account_ids) > 1 else ""
        job_runner.set_progress(job_id, message=f"Importing {email}{position}")
        service = GmailSyncService(account_id=account_id)
        try:
            service.run(job_id, force_full=full_resync, continue_sync=continue_sync)
        except JobPaused:
            _record_result(account_id, result=f"Paused: {_summary(service.counts)} so far", error=None)
            logger.info("Import of %s paused: %s so far", email, _summary(service.counts))
            raise
        except Exception as exc:
            reason = describe_import_error(exc)
            logger.exception("Import of %s (account %s, %s) failed: %s", email, account_id, service.mode, reason)
            _record_result(account_id, result=_summary(service.counts) if any(service.counts.values()) else None, error=reason)
            results.append((email, None, reason))
            continue
        summary = _summary(service.counts)
        logger.info("Import of %s (account %s, %s) finished: %s", email, account_id, service.mode, summary)
        _record_result(account_id, result=f"{service.mode.capitalize()}: {summary}", error=None)
        results.append((email, service.counts, None))
        _run_cleanup_rules(job_id, account_id)

    with SessionLocal() as db:
        scan_archive_promotions(db, account_ids)
        pending = pending_analysis_count(db)
    succeeded = [(email, counts) for email, counts, error in results if counts is not None]
    failed = [(email, error) for email, counts, error in results if error is not None]
    new_total = sum(counts["new"] for _, counts in succeeded)
    message = f"Imported {new_total:,} new emails." if new_total else "No new emails since the last import."
    if len(succeeded) > 1:
        message += " " + " · ".join(f"{email}: {_summary(counts)}" for email, counts in succeeded) + "."
    if pending:
        message += f" {pending:,} waiting for analysis."
    if failed:
        problems = " ".join(f"{email}: {error}" for email, error in failed)
        if not succeeded:
            raise RuntimeError(problems)
        message += f" Could not import {problems}"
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
