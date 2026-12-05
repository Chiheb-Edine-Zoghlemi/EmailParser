from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.database.session import get_db
from app.models import ActionHistory, CleanupProposal, Email
from app.models.models import CleanupProposal as CleanupProposalModel
from app.schemas.cleanup import (
    CleanupActionResponse,
    CleanupEmailSample,
    CleanupHistoryItem,
    CleanupHistoryResponse,
    CleanupProposalItem,
    CleanupProposalList,
    CleanupScanResponse,
)
from app.services.cleanup.recommendations import MIN_AGE_DAYS, is_protected_email, scan_archive_promotions
from app.services.gmail.auth import GmailAuthenticationError, GMAIL_MODIFY_SCOPE, build_client, load_credentials

router = APIRouter(prefix="/cleanup", tags=["cleanup"])


def _proposal_item(proposal: CleanupProposal) -> CleanupProposalItem:
    emails = sorted(proposal.emails, key=lambda email: (email.received_at is None, email.received_at), reverse=True)
    samples = []
    for email in emails[:3]:
        latest = max(email.classifications, key=lambda item: item.id, default=None)
        samples.append(CleanupEmailSample(
            id=email.id,
            subject=email.subject or "(no subject)",
            sender_name=email.sender_name,
            sender_email=email.sender_email,
            received_at=email.received_at,
            importance_score=latest.importance_score if latest else 0,
        ))
    return CleanupProposalItem(
        id=proposal.id,
        group_name=proposal.group_name,
        reason=proposal.reason,
        recommended_action=proposal.recommended_action,
        confidence=proposal.confidence,
        status=proposal.status,
        email_count=len(emails),
        samples=samples,
        sender_email=emails[0].sender_email if emails else None,
    )


@router.get("/proposals", response_model=CleanupProposalList, summary="List pending local cleanup recommendations")
def list_proposals(account_id: int | None = None, db: Session = Depends(get_db)) -> CleanupProposalList:
    query = select(CleanupProposalModel).where(CleanupProposalModel.status.in_(("proposed", "awaiting_review")))
    if account_id is not None:
        query = query.where(CleanupProposalModel.account_id == account_id)
    proposals = db.scalars(
        query
        .options(selectinload(CleanupProposalModel.emails).selectinload(Email.classifications))
        .order_by(CleanupProposalModel.created_at.desc())
    ).all()
    return CleanupProposalList(items=[_proposal_item(item) for item in proposals])


@router.post("/scan", response_model=CleanupScanResponse, summary="Find older read Promotions messages for review")
def scan_proposals(db: Session = Depends(get_db)) -> CleanupScanResponse:
    created = scan_archive_promotions(db)
    message = f"Created {created} new recommendation group{'' if created == 1 else 's'}. No Gmail messages were changed."
    if not created:
        message = "No new groups matched the safe archive rules. No Gmail messages were changed."
    return CleanupScanResponse(created=created, message=message)


@router.post("/proposals/{proposal_id}/dismiss", response_model=CleanupActionResponse, summary="Dismiss a cleanup recommendation")
def dismiss_proposal(proposal_id: int, db: Session = Depends(get_db)) -> CleanupActionResponse:
    proposal = db.get(CleanupProposalModel, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Cleanup recommendation not found")
    if proposal.status not in {"proposed", "awaiting_review"}:
        raise HTTPException(status_code=409, detail="This cleanup recommendation has already been reviewed")
    proposal.status = "dismissed"
    db.add(ActionHistory(
        proposal_id=proposal.id,
        action="dismiss",
        result="dismissed",
        approved_by_user=True,
        details={"group_name": proposal.group_name},
    ))
    db.commit()
    return CleanupActionResponse(proposal_id=proposal.id, status=proposal.status, succeeded=0, failed=0, message="Recommendation dismissed.")


@router.post("/proposals/{proposal_id}/archive", response_model=CleanupActionResponse, summary="Archive a reviewed group of Gmail messages")
def archive_proposal(proposal_id: int, db: Session = Depends(get_db)) -> CleanupActionResponse:
    settings = get_settings()
    if not settings.enable_gmail_modifications:
        raise HTTPException(status_code=409, detail="Gmail modifications are disabled. Enable them in the backend settings and reconnect Gmail before archiving.")
    proposal = db.scalar(
        select(CleanupProposalModel)
        .where(CleanupProposalModel.id == proposal_id)
        .options(selectinload(CleanupProposalModel.emails).selectinload(Email.classifications))
    )
    if proposal is None:
        raise HTTPException(status_code=404, detail="Cleanup recommendation not found")
    if proposal.status not in {"proposed", "awaiting_review"}:
        raise HTTPException(status_code=409, detail="This cleanup recommendation has already been reviewed")
    if proposal.recommended_action != "archive":
        raise HTTPException(status_code=409, detail="This recommendation does not support archive actions")
    try:
        if proposal.account_id is None:
            raise GmailAuthenticationError("This group has no Gmail account. Run a new cleanup scan.")
        credentials = load_credentials(proposal.account_id)
        if not credentials.has_scopes([GMAIL_MODIFY_SCOPE]):
            raise GmailAuthenticationError("Reconnect this account to grant archive access before approving this action.")
        gmail = build_client(credentials)
    except GmailAuthenticationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    cutoff = datetime.now(UTC) - timedelta(days=MIN_AGE_DAYS)
    pending = []
    outcomes: dict[int, tuple[str, dict]] = {}
    for email in proposal.emails:
        latest = max(email.classifications, key=lambda item: item.id, default=None)
        received_at = email.received_at
        if received_at and received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=UTC)
        still_eligible = (
            email.is_in_inbox
            and email.is_read
            and "CATEGORY_PROMOTIONS" in {str(label).upper() for label in (email.gmail_labels or [])}
            and received_at is not None
            and received_at < cutoff
            and not is_protected_email(latest)
        )
        if still_eligible:
            pending.append(email)
        else:
            outcomes[email.id] = ("skipped", {"gmail_id": email.gmail_id, "reason": "No longer matches the safe archive rules"})
    first_error = None
    for offset in range(0, len(pending), 1000):
        batch = pending[offset:offset + 1000]
        try:
            gmail.users().messages().batchModify(
                userId="me",
                body={"ids": [email.gmail_id for email in batch], "removeLabelIds": ["INBOX"]},
            ).execute()
            for email in batch:
                email.is_in_inbox = False
                email.gmail_labels = [label for label in (email.gmail_labels or []) if label != "INBOX"]
                outcomes[email.id] = ("completed", {"gmail_id": email.gmail_id, "action": "remove INBOX label"})
        except Exception as exc:
            first_error = str(exc)[:500]
            for email in pending[offset:]:
                outcomes[email.id] = ("failed", {"gmail_id": email.gmail_id, "error": first_error})
            # Stop after an API failure; in particular, do not multiply Gmail
            # quota errors with one request per message.
            break

    for email in proposal.emails:
        result, detail = outcomes[email.id]
        db.add(ActionHistory(
            email_id=email.id,
            proposal_id=proposal.id,
            action="archive",
            result=result,
            approved_by_user=True,
            details=detail,
        ))

    succeeded = sum(result == "completed" for result, _ in outcomes.values())
    failed = sum(result == "failed" for result, _ in outcomes.values())
    skipped = sum(result == "skipped" for result, _ in outcomes.values())

    proposal.status = "completed" if failed == 0 and skipped == 0 else "awaiting_review"
    db.commit()
    message = f"Archived {succeeded} message{'' if succeeded == 1 else 's'}."
    if failed:
        message += f" {failed} failed and remain available for review."
        if first_error:
            message += f" Gmail reported: {first_error}"
    if skipped:
        message += f" {skipped} no longer matched the safe rules and were not changed."
    return CleanupActionResponse(proposal_id=proposal.id, status=proposal.status, succeeded=succeeded, failed=failed, message=message)


@router.get("/history", response_model=CleanupHistoryResponse, summary="View cleanup decision and action history")
def cleanup_history(db: Session = Depends(get_db)) -> CleanupHistoryResponse:
    rows = db.scalars(select(ActionHistory).where(ActionHistory.proposal_id.is_not(None)).order_by(ActionHistory.created_at.desc()).limit(100)).all()
    return CleanupHistoryResponse(items=[CleanupHistoryItem(
        id=row.id,
        proposal_id=row.proposal_id,
        email_id=row.email_id,
        action=row.action,
        result=row.result,
        approved_by_user=row.approved_by_user,
        created_at=row.created_at,
        details=row.details or {},
    ) for row in rows])
