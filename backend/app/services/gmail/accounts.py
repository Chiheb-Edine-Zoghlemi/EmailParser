"""Connected Gmail accounts: add (sign in), list with status, and remove."""

import logging

from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import Email, GmailAccount, SyncState
from app.services.knowledge.taxonomy import seed_default_taxonomy
from app.services.gmail.auth import (
    authenticate_interactively,
    build_client,
    new_token_file,
    save_token,
    scopes_for,
    token_has_modify_scope,
    token_path_for,
)

logger = logging.getLogger(__name__)


def resume_available(state: SyncState | None) -> bool:
    return bool(
        state
        and (
            state.status in {"syncing", "sync_incomplete"}
            or state.full_sync_generation
            or state.incremental_sync_start_history_id
        )
    )


def connect_account(_job_id: int, *, expected_account_id: int | None = None, allow_modifications: bool = False) -> None:
    """Sign in with Google and add the account, or refresh it if it already exists.

    With ``expected_account_id`` this re-signs one existing account, for example
    to grant (``allow_modifications``) the permission cleanup actions need.
    """
    hint = None
    if expected_account_id is not None:
        with SessionLocal() as db:
            expected = db.get(GmailAccount, expected_account_id)
            if expected is None:
                raise RuntimeError("This account is no longer connected.")
            hint = expected.email
    credentials = authenticate_interactively(scopes_for(allow_modifications), login_hint=hint)
    profile = build_client(credentials).users().getProfile(userId="me").execute()
    email = str(profile.get("emailAddress") or "").strip().lower()
    if not email:
        raise RuntimeError("Google did not return the account's email address.")
    if hint and email != hint.lower():
        raise RuntimeError(f"You signed in as {email}, but this was for {hint}. Try again and choose {hint}.")
    with SessionLocal() as db:
        account = db.scalar(select(GmailAccount).where(func.lower(GmailAccount.email) == email))
        if account is None:
            first = db.scalar(select(func.count(GmailAccount.id))) == 0
            account = GmailAccount(email=email, token_file="pending")
            db.add(account)
            db.flush()
            account.token_file = new_token_file(account.id, first=first)
            # Each mailbox starts with its own starter categories and document types.
            seed_default_taxonomy(db, account.id)
        save_token(token_path_for(account), credentials)
        if allow_modifications:
            account.allow_modifications = True
        state = db.get(SyncState, account.id) or SyncState(id=account.id)
        state.account_email = email
        if state.status in {None, "", "disconnected"}:
            state.status = "connected"
        db.add(state)
        db.commit()
        logger.info("Connected Gmail account %s as account %s", email, account.id)


def account_rows(db: Session) -> list[dict]:
    unread = func.coalesce(func.sum(case((Email.is_read.is_(False), 1), else_=0)), 0)
    counts = {
        account_id: (total, unread_count)
        for account_id, total, unread_count in db.execute(
            select(Email.account_id, func.count(Email.id), unread).group_by(Email.account_id)
        )
    }
    rows = []
    for account in db.scalars(select(GmailAccount).order_by(GmailAccount.id)):
        state = db.get(SyncState, account.id)
        total, unread_count = counts.get(account.id, (0, 0))
        rows.append({
            "id": account.id,
            "email": account.email,
            "signed_in": token_path_for(account).is_file(),
            "status": state.status if state else "connected",
            "last_successful_sync_at": state.last_successful_sync_at if state else None,
            "last_attempt_at": state.last_attempt_at if state else None,
            "last_result": state.last_result if state else None,
            "last_error": state.last_error if state else None,
            "resume_available": resume_available(state),
            "allow_modifications": account.allow_modifications,
            # Allowed, and the saved sign-in actually carries the permission.
            "can_modify": account.allow_modifications and token_has_modify_scope(account),
            "email_count": total,
            "unread_count": unread_count,
            "created_at": account.created_at,
        })
    return rows


def remove_account(db: Session, account_id: int) -> int:
    """Delete the account, its emails (with their analysis), import state, and token."""
    account = db.get(GmailAccount, account_id)
    if account is None:
        raise LookupError("Account not found")
    removed = int(db.scalar(select(func.count(Email.id)).where(Email.account_id == account_id)) or 0)
    # Explicit deletes: the foreign-key cascade also covers this, but only when
    # SQLite foreign keys are on, which is not guaranteed for every connection.
    db.execute(delete(Email).where(Email.account_id == account_id))
    state = db.get(SyncState, account_id)
    if state is not None:
        db.delete(state)
    token = token_path_for(account)
    db.delete(account)
    db.commit()
    try:
        token.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not delete the token file %s", token)
    return removed
