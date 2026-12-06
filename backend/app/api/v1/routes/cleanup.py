from collections import defaultdict
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from googleapiclient.errors import HttpError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database.session import get_db
from app.models import ActionHistory, CleanupExclusion, CleanupProposal, CleanupRule, Email, GmailAccount
from app.schemas.cleanup import (
    CleanupActionResponse,
    CleanupApplyRequest,
    CleanupBatch,
    CleanupDismissedItem,
    CleanupDismissedResponse,
    CleanupEmailSample,
    CleanupHistoryResponse,
    CleanupProposalItem,
    CleanupProposalList,
    CleanupRuleItem,
    CleanupRuleRequest,
    CleanupRuleUpdate,
    CleanupScanResponse,
    CleanupUnsubscribeResponse,
)
from app.services.cleanup.actions import ACTIONS, UNDO_DAYS, apply_action, undo_batch, unsubscribe
from app.services.cleanup.recommendations import OPEN_STATUSES, RECENT_WINDOW, SNOOZE_DAYS, emails_for_key, scan_archive_promotions
from app.services.gmail.auth import GmailAuthenticationError, token_has_modify_scope

router = APIRouter(prefix="/cleanup", tags=["cleanup"])


def _sample(email: Email) -> CleanupEmailSample:
    return CleanupEmailSample(
        id=email.id, subject=email.subject or "(no subject)", sender_name=email.sender_name,
        sender_email=email.sender_email, received_at=email.received_at, is_read=email.is_read,
    )


def _newest_first(emails: list[Email]) -> list[Email]:
    return sorted(emails, key=lambda email: (email.received_at is None, email.received_at), reverse=True)


def _open_proposal(db: Session, proposal_id: int) -> CleanupProposal:
    proposal = db.scalar(select(CleanupProposal).where(CleanupProposal.id == proposal_id).options(selectinload(CleanupProposal.emails)))
    if proposal is None:
        raise HTTPException(status_code=404, detail="Cleanup suggestion not found")
    if proposal.status not in OPEN_STATUSES:
        raise HTTPException(status_code=409, detail="This suggestion is no longer open. Run a new scan.")
    return proposal


def _account(db: Session, account_id: int | None) -> GmailAccount:
    account = db.get(GmailAccount, account_id) if account_id is not None else None
    if account is None:
        raise HTTPException(status_code=409, detail="This suggestion has no connected account. Run a new scan.")
    return account


@router.get("/proposals", response_model=CleanupProposalList, summary="List open cleanup suggestions, biggest first")
def list_proposals(account_id: int | None = None, db: Session = Depends(get_db)) -> CleanupProposalList:
    query = select(CleanupProposal).where(CleanupProposal.status.in_(OPEN_STATUSES)).options(selectinload(CleanupProposal.emails))
    if account_id is not None:
        query = query.where(CleanupProposal.account_id == account_id)
    proposals = list(db.scalars(query))
    accounts = {account.id: account for account in db.scalars(select(GmailAccount))}
    can_modify = {account.id: account.allow_modifications and token_has_modify_scope(account) for account in accounts.values()}
    inbox = dict(db.execute(select(Email.account_id, func.count(Email.id)).where(Email.is_in_inbox.is_(True)).group_by(Email.account_id)).all())
    items = []
    for proposal in proposals:
        emails = _newest_first(proposal.emails)
        if not emails:
            continue
        recent = list(db.scalars(
            emails_for_key(db, proposal.account_id, proposal.sender_key).order_by(Email.received_at.desc()).limit(RECENT_WINDOW)
        )) if proposal.sender_key else []
        with_header = [email for email in emails if email.list_unsubscribe]
        account = accounts.get(proposal.account_id)
        items.append(CleanupProposalItem(
            id=proposal.id,
            group_name=proposal.group_name,
            kind=proposal.kind,
            status=proposal.status,
            account_id=proposal.account_id,
            account_email=account.email if account else None,
            can_modify=can_modify.get(proposal.account_id, False),
            email_count=len(emails),
            unread_count=sum(not email.is_read for email in emails),
            inbox_share=round(len(emails) * 100 / inbox[proposal.account_id], 1) if inbox.get(proposal.account_id) else 0,
            recent_opened=sum(email.is_read for email in recent),
            recent_total=len(recent),
            addresses=sorted({email.sender_email for email in emails if email.sender_email})[:5],
            can_unsubscribe=bool(with_header),
            one_click_unsubscribe=bool(with_header and with_header[0].list_unsubscribe_one_click),
            entity_id=proposal.entity_id,
            samples=[_sample(email) for email in emails[:5]],
        ))
    items.sort(key=lambda item: (-item.email_count, item.group_name.casefold()))
    return CleanupProposalList(items=items)


@router.get("/proposals/{proposal_id}/emails", response_model=list[CleanupEmailSample], summary="Every email in a suggestion, for review")
def proposal_emails(proposal_id: int, db: Session = Depends(get_db)) -> list[CleanupEmailSample]:
    proposal = _open_proposal(db, proposal_id)
    return [_sample(email) for email in _newest_first(proposal.emails)]


@router.post("/scan", response_model=CleanupScanResponse, summary="Find old newsletters and promotions to clean up")
def scan_proposals(account_id: int | None = None, db: Session = Depends(get_db)) -> CleanupScanResponse:
    counts = scan_archive_promotions(db, [account_id] if account_id is not None else None)
    found = counts["created"] + counts["updated"]
    message = (
        f"Found {found} group{'' if found == 1 else 's'} to review ({counts['created']} new). Nothing changed in Gmail."
        if found else "Nothing to clean up right now. Nothing changed in Gmail."
    )
    return CleanupScanResponse(created=counts["created"], updated=counts["updated"], message=message)


@router.post("/proposals/{proposal_id}/apply", response_model=CleanupActionResponse, summary="Archive, mark read, or trash a group (or chosen emails)")
def apply_proposal(proposal_id: int, request: CleanupApplyRequest, db: Session = Depends(get_db)) -> CleanupActionResponse:
    proposal = _open_proposal(db, proposal_id)
    account = _account(db, proposal.account_id)
    if not account.allow_modifications:
        raise HTTPException(status_code=409, detail=f"Cleanup actions are off for {account.email}. Turn on \"Allow cleanup actions\" in Settings.")
    chosen = proposal.emails
    if request.email_ids is not None:
        wanted = set(request.email_ids)
        chosen = [email for email in proposal.emails if email.id in wanted]
        if not chosen:
            raise HTTPException(status_code=422, detail="Choose at least one email of this group.")
    try:
        result = apply_action(db, account.id, chosen, request.action, proposal_id=proposal.id)
    except GmailAuthenticationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HttpError as exc:
        raise HTTPException(status_code=502, detail="Gmail rejected the change. Nothing was recorded as done.") from exc
    acted = {email.id for email in chosen}
    remaining = [email for email in proposal.emails if email.id not in acted]
    proposal.emails = remaining
    proposal.status = "completed" if not remaining and not result.failed else "proposed"
    db.commit()
    return CleanupActionResponse(
        proposal_id=proposal.id, status=proposal.status, batch_id=result.batch_id,
        succeeded=result.succeeded, skipped=result.skipped, failed=result.failed, message=result.message(request.action),
    )


@router.post("/proposals/{proposal_id}/unsubscribe", response_model=CleanupUnsubscribeResponse, summary="Unsubscribe from this sender's newsletter")
def unsubscribe_proposal(proposal_id: int, db: Session = Depends(get_db)) -> CleanupUnsubscribeResponse:
    proposal = _open_proposal(db, proposal_id)
    newest = next((email for email in _newest_first(proposal.emails) if email.list_unsubscribe), None)
    if newest is None:
        raise HTTPException(status_code=409, detail="This sender does not offer a way to unsubscribe.")
    try:
        result = unsubscribe(newest)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"The sender's unsubscribe service did not respond: {str(exc)[:160]}") from exc
    db.add(ActionHistory(
        email_id=newest.id, proposal_id=proposal.id, action="unsubscribe",
        result="completed" if result.method == "one_click" else "opened", approved_by_user=True, batch_id=str(uuid4()),
        details={"method": result.method, "account_id": proposal.account_id, "subject": (newest.subject or "")[:200]},
    ))
    db.commit()
    messages = {
        "one_click": f"Unsubscribed from {proposal.group_name}. New emails may take a few days to stop.",
        "link": f"{proposal.group_name}'s unsubscribe page opens in a new tab. Finish there.",
        "mailto": f"Your mail app opens an unsubscribe email to {proposal.group_name}. Send it to finish.",
    }
    return CleanupUnsubscribeResponse(method=result.method, url=result.url, message=messages[result.method])


@router.post("/proposals/{proposal_id}/snooze", summary="Hide a suggestion for 90 days")
def snooze_proposal(proposal_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    proposal = _open_proposal(db, proposal_id)
    proposal.status = "snoozed"
    proposal.snoozed_until = datetime.now(UTC) + timedelta(days=SNOOZE_DAYS)
    db.commit()
    return {"status": "snoozed", "message": f"Hidden for {SNOOZE_DAYS} days."}


@router.post("/proposals/{proposal_id}/never", summary="Never suggest this sender again")
def never_suggest(proposal_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    proposal = _open_proposal(db, proposal_id)
    if proposal.sender_key and db.scalar(select(CleanupExclusion.id).where(
        CleanupExclusion.account_id == proposal.account_id, CleanupExclusion.sender_key == proposal.sender_key,
    )) is None:
        db.add(CleanupExclusion(account_id=proposal.account_id, sender_key=proposal.sender_key, label=proposal.group_name))
    proposal.status = "dismissed"
    db.commit()
    return {"status": "dismissed", "message": f"{proposal.group_name} will not be suggested again."}


@router.get("/dismissed", response_model=CleanupDismissedResponse, summary="Senders hidden from suggestions")
def dismissed(account_id: int | None = None, db: Session = Depends(get_db)) -> CleanupDismissedResponse:
    emails = dict(db.execute(select(GmailAccount.id, GmailAccount.email)).all())
    exclusions = select(CleanupExclusion).order_by(CleanupExclusion.created_at.desc())
    snoozed = select(CleanupProposal).where(CleanupProposal.status == "snoozed").order_by(CleanupProposal.snoozed_until)
    if account_id is not None:
        exclusions = exclusions.where(CleanupExclusion.account_id == account_id)
        snoozed = snoozed.where(CleanupProposal.account_id == account_id)
    items = [
        CleanupDismissedItem(id=item.id, kind="never", label=item.label, account_email=emails.get(item.account_id), created_at=item.created_at)
        for item in db.scalars(exclusions)
    ]
    items += [
        CleanupDismissedItem(id=item.id, kind="snoozed", label=item.group_name, account_email=emails.get(item.account_id), until=item.snoozed_until, created_at=item.created_at)
        for item in db.scalars(snoozed)
    ]
    return CleanupDismissedResponse(items=items)


@router.post("/dismissed/{kind}/{item_id}/restore", summary="Suggest a hidden sender again")
def restore(kind: str, item_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    if kind == "never":
        exclusion = db.get(CleanupExclusion, item_id)
        if exclusion is None:
            raise HTTPException(status_code=404, detail="Not found")
        db.delete(exclusion)
    elif kind == "snoozed":
        proposal = db.get(CleanupProposal, item_id)
        if proposal is None or proposal.status != "snoozed":
            raise HTTPException(status_code=404, detail="Not found")
        proposal.status, proposal.snoozed_until = "proposed", None
    else:
        raise HTTPException(status_code=404, detail="Not found")
    db.commit()
    return {"status": "restored", "message": "It can be suggested again; run a scan to see it."}


@router.post("/proposals/{proposal_id}/rule", response_model=CleanupRuleItem, summary="Always apply an action to this sender's old emails")
def create_rule(proposal_id: int, request: CleanupRuleRequest, db: Session = Depends(get_db)) -> CleanupRuleItem:
    proposal = _open_proposal(db, proposal_id)
    if not proposal.sender_key:
        raise HTTPException(status_code=409, detail="Run a new scan before creating a rule for this group.")
    rule = db.scalar(select(CleanupRule).where(CleanupRule.account_id == proposal.account_id, CleanupRule.sender_key == proposal.sender_key))
    if rule is None:
        rule = CleanupRule(account_id=proposal.account_id, sender_key=proposal.sender_key, label=proposal.group_name, action=request.action, applied_count=0)
        db.add(rule)
    rule.action, rule.min_age_days, rule.enabled = request.action, request.min_age_days, True
    db.commit()
    return _rule_item(db, rule)


def _rule_item(db: Session, rule: CleanupRule) -> CleanupRuleItem:
    account = db.get(GmailAccount, rule.account_id) if rule.account_id else None
    return CleanupRuleItem(
        id=rule.id, label=rule.label, account_id=rule.account_id, account_email=account.email if account else None,
        action=rule.action, min_age_days=rule.min_age_days, enabled=rule.enabled, applied_count=rule.applied_count,
        last_run_at=rule.last_run_at, created_at=rule.created_at,
    )


@router.get("/rules", response_model=list[CleanupRuleItem], summary="List automatic cleanup rules")
def list_rules(account_id: int | None = None, db: Session = Depends(get_db)) -> list[CleanupRuleItem]:
    query = select(CleanupRule).order_by(CleanupRule.created_at.desc())
    if account_id is not None:
        query = query.where(CleanupRule.account_id == account_id)
    return [_rule_item(db, rule) for rule in db.scalars(query)]


@router.patch("/rules/{rule_id}", response_model=CleanupRuleItem, summary="Turn a rule on or off, or change it")
def update_rule(rule_id: int, request: CleanupRuleUpdate, db: Session = Depends(get_db)) -> CleanupRuleItem:
    rule = db.get(CleanupRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    for field in ("enabled", "action", "min_age_days"):
        value = getattr(request, field)
        if value is not None:
            setattr(rule, field, value)
    db.commit()
    return _rule_item(db, rule)


@router.delete("/rules/{rule_id}", summary="Delete a rule (its past actions stay in the history)")
def delete_rule(rule_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    rule = db.get(CleanupRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    db.delete(rule)
    db.commit()
    return {"status": "deleted"}


@router.get("/history", response_model=CleanupHistoryResponse, summary="Recent cleanup actions, one entry per action")
def cleanup_history(account_id: int | None = None, db: Session = Depends(get_db)) -> CleanupHistoryResponse:
    rows = [
        row for row in db.scalars(
            select(ActionHistory).where(ActionHistory.batch_id.is_not(None))
            .order_by(ActionHistory.created_at.desc(), ActionHistory.id.desc()).limit(4000)
        )
        if account_id is None or (row.details or {}).get("account_id") == account_id
    ][:2000]
    groups: dict[str, list[ActionHistory]] = defaultdict(list)
    for row in rows:
        groups[row.batch_id].append(row)
    names = dict(db.execute(select(CleanupProposal.id, CleanupProposal.group_name)).all())
    rule_names = dict(db.execute(select(CleanupRule.id, CleanupRule.label)).all())
    accounts = dict(db.execute(select(GmailAccount.id, GmailAccount.email)).all())
    now = datetime.now(UTC)
    items = []
    for batch_id, batch in groups.items():
        first = batch[0]
        created = first.created_at
        succeeded = sum(row.result == "completed" for row in batch)
        undone = next((row.undone_at for row in batch if row.undone_at), None)
        rule_id = first.details.get("rule_id")
        items.append(CleanupBatch(
            batch_id=batch_id,
            action=first.action,
            group_name=names.get(first.proposal_id) or rule_names.get(rule_id),
            account_email=accounts.get(first.details.get("account_id")),
            by_rule=bool(rule_id),
            succeeded=succeeded,
            failed=sum(row.result == "failed" for row in batch),
            created_at=created,
            undone_at=undone,
            can_undo=first.action in ACTIONS and succeeded > 0 and undone is None and now - created <= timedelta(days=UNDO_DAYS),
            subjects=[row.details.get("subject", "") for row in batch[:3] if row.details.get("subject")],
        ))
    items.sort(key=lambda item: item.created_at, reverse=True)
    return CleanupHistoryResponse(items=items[:100])


@router.post("/history/{batch_id}/undo", summary="Undo a cleanup action (within 30 days)")
def undo(batch_id: str, db: Session = Depends(get_db)) -> dict[str, str | int]:
    try:
        count = undo_batch(db, batch_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except GmailAuthenticationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HttpError as exc:
        raise HTTPException(status_code=502, detail="Gmail rejected the undo. Try again later.") from exc
    db.commit()
    return {"status": "undone", "restored": count}
