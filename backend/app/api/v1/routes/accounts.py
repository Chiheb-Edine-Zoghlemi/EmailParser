from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import GmailAccount, ProcessingJob
from app.schemas.dashboard import AccountResponse, JobStartResponse
from app.services.gmail.accounts import account_rows, connect_account, remove_account
from app.services.gmail.auth import credentials_file
from app.services.jobs import JobAlreadyRunning, job_runner

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountResponse], summary="List connected Gmail accounts with their import status")
def list_accounts(db: Session = Depends(get_db)) -> list[AccountResponse]:
    return [AccountResponse(**row) for row in account_rows(db)]


@router.delete("/{account_id}", summary="Remove an account and all of its emails from this archive")
def delete_account(account_id: int, db: Session = Depends(get_db)) -> dict[str, int | str]:
    running = db.scalar(select(ProcessingJob.id).where(ProcessingJob.status.in_(("queued", "running"))).limit(1))
    if running is not None:
        raise HTTPException(status_code=409, detail="Wait until the running import or analysis finishes, or pause it.")
    try:
        removed = remove_account(db, account_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "removed", "account_id": account_id, "removed_emails": removed}


@router.post(
    "/{account_id}/cleanup-access",
    summary="Allow or stop cleanup actions (archive, mark read, trash) for one account",
)
def set_cleanup_access(account_id: int, allow: bool = Body(embed=True), db: Session = Depends(get_db)):
    account = db.get(GmailAccount, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if not allow:
        account.allow_modifications = False
        db.commit()
        return {"status": "disallowed"}
    if not credentials_file().is_file():
        raise HTTPException(status_code=409, detail="Google OAuth credentials are missing.")
    try:
        # Google asks the user to approve the extra permission for this account.
        job = job_runner.start(
            "gmail_oauth",
            lambda job_id: connect_account(job_id, expected_account_id=account_id, allow_modifications=True),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)
