from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import ProcessingJob
from app.schemas.dashboard import AccountResponse
from app.services.gmail.accounts import account_rows, remove_account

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
