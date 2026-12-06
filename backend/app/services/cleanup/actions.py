"""Cleanup actions on Gmail: archive, mark as read, trash, undo, unsubscribe, and rules.

Every action over a set of emails is one batch in ``action_history`` and can be
undone for 30 days: archiving puts the Inbox label back, marking read puts the
Unread label back, and trash moves messages out of the trash (Gmail keeps
trashed mail for 30 days). Nothing is ever deleted permanently.
"""

import ipaddress
import logging
import re
import socket
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActionHistory, CleanupProposal, CleanupRule, Email
from app.services.cleanup.recommendations import (
    emails_for_key,
    latest_classifications,
    protected_category_emails,
    protection_reason,
)
from app.services.gmail.auth import gmail_client

logger = logging.getLogger(__name__)
ACTIONS = ("archive", "mark_read", "trash")
UNDO_DAYS = 30
ACTION_LABELS = {"archive": "Archived", "mark_read": "Marked as read", "trash": "Moved to trash", "unsubscribe": "Unsubscribed"}


@dataclass
class ActionResult:
    batch_id: str | None
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0
    error: str | None = None

    def message(self, action: str) -> str:
        text = f"{ACTION_LABELS.get(action, action)} {self.succeeded:,} email{'' if self.succeeded == 1 else 's'}."
        if self.skipped:
            text += f" {self.skipped:,} skipped (protected or already done)."
        if self.failed:
            text += f" {self.failed:,} failed: {self.error}"
        return text


def _needs_action(email: Email, action: str) -> bool:
    labels = set(email.gmail_labels or [])
    if action == "archive":
        return email.is_in_inbox
    if action == "mark_read":
        return not email.is_read
    return "TRASH" not in labels


def _apply_locally(email: Email, action: str, *, undo: bool = False) -> None:
    labels = [label for label in (email.gmail_labels or [])]
    if action == "archive":
        email.is_in_inbox = undo
        labels = sorted({*labels, "INBOX"}) if undo else [label for label in labels if label != "INBOX"]
    elif action == "mark_read":
        email.is_read = not undo
        labels = sorted({*labels, "UNREAD"}) if undo else [label for label in labels if label != "UNREAD"]
    elif action == "trash":
        labels = [label for label in labels if label != "TRASH"] if undo else sorted({*labels, "TRASH"})
        email.is_in_inbox = "INBOX" in labels
        email.is_trashed = not undo
    email.gmail_labels = labels


def _modify(gmail, ids: list[str], action: str, *, undo: bool) -> None:
    """Change Gmail labels in batches of 1,000 (the API limit)."""
    label = {"archive": "INBOX", "mark_read": "UNREAD"}[action]
    body_key = "addLabelIds" if undo else "removeLabelIds"
    for offset in range(0, len(ids), 1000):
        gmail.users().messages().batchModify(userId="me", body={"ids": ids[offset:offset + 1000], body_key: [label]}).execute()


def apply_action(
    db: Session,
    account_id: int,
    emails: list[Email],
    action: str,
    *,
    proposal_id: int | None = None,
    rule_id: int | None = None,
    gmail=None,
) -> ActionResult:
    """Run one cleanup action over emails of one account, as one undoable batch."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown action: {action}")
    ids = [email.id for email in emails]
    latest = latest_classifications(db, ids)
    protected = protected_category_emails(db, ids)
    targets, skipped = [], 0
    for email in emails:
        # Check again at the moment of acting: labels or analysis may have changed.
        if email.account_id != account_id or not _needs_action(email, action) or protection_reason(email, latest.get(email.id), email.id in protected):
            skipped += 1
        else:
            targets.append(email)
    result = ActionResult(batch_id=None, skipped=skipped)
    if not targets:
        return result
    gmail = gmail or gmail_client(account_id, require_modify=True)
    result.batch_id = str(uuid4())
    done: list[Email] = []
    try:
        if action == "trash":
            for email in targets:
                gmail.users().messages().trash(userId="me", id=email.gmail_id).execute()
                done.append(email)
        else:
            _modify(gmail, [email.gmail_id for email in targets], action, undo=False)
            done = list(targets)
    except Exception as exc:
        logger.exception("Cleanup %s failed", action)
        result.error = str(exc)[:300]
    done_ids = {email.id for email in done}
    for email in targets:
        ok = email.id in done_ids
        if ok:
            _apply_locally(email, action)
        db.add(ActionHistory(
            email_id=email.id,
            proposal_id=proposal_id,
            action=action,
            result="completed" if ok else "failed",
            approved_by_user=rule_id is None,
            batch_id=result.batch_id,
            details={"gmail_id": email.gmail_id, "account_id": account_id, "rule_id": rule_id, "subject": (email.subject or "")[:200]},
        ))
    result.succeeded = len(done)
    result.failed = len(targets) - len(done)
    db.flush()
    return result


def undo_batch(db: Session, batch_id: str, *, gmail=None, now: datetime | None = None) -> int:
    rows = list(db.scalars(select(ActionHistory).where(
        ActionHistory.batch_id == batch_id, ActionHistory.result == "completed", ActionHistory.undone_at.is_(None),
    )))
    if not rows:
        raise LookupError("Nothing to undo in this batch.")
    action = rows[0].action
    if action not in ACTIONS:
        raise ValueError("This action cannot be undone.")
    created = rows[0].created_at
    if created and created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    if created and (now or datetime.now(UTC)) - created > timedelta(days=UNDO_DAYS):
        raise ValueError(f"Actions can only be undone for {UNDO_DAYS} days.")
    account_id = rows[0].details.get("account_id")
    gmail = gmail or gmail_client(account_id, require_modify=True)
    gmail_ids = [row.details.get("gmail_id") for row in rows if row.details.get("gmail_id")]
    if action == "trash":
        for gmail_id in gmail_ids:
            gmail.users().messages().untrash(userId="me", id=gmail_id).execute()
    else:
        _modify(gmail, gmail_ids, action, undo=True)
    stamp = now or datetime.now(UTC)
    for row in rows:
        row.undone_at = stamp
        if row.email_id is not None:
            email = db.get(Email, row.email_id)
            if email is not None:
                _apply_locally(email, action, undo=True)
    if rows[0].proposal_id:
        proposal = db.get(CleanupProposal, rows[0].proposal_id)
        if proposal is not None and proposal.status == "completed":
            proposal.status = "proposed"
    db.flush()
    return len(rows)


# --------------------------------------------------------------------------
# Unsubscribe (RFC 2369 List-Unsubscribe, RFC 8058 one-click)
# --------------------------------------------------------------------------
@dataclass
class UnsubscribeResult:
    method: str  # one_click (done here), link (open in browser), mailto (open in mail app)
    url: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def parse_list_unsubscribe(header: str | None) -> tuple[list[str], list[str]]:
    urls = [value.strip() for value in re.findall(r"<([^>]+)>", header or "")]
    https = [url for url in urls if url.lower().startswith("https://")]
    mailto = [url for url in urls if url.lower().startswith("mailto:")]
    return https, mailto


def _public_host(url: str) -> bool:
    """Only contact public internet hosts, never this machine or the local network."""
    host = urllib.parse.urlparse(url).hostname
    if not host:
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        return False
    return bool(addresses) and all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses)


def unsubscribe(email: Email, *, post=None) -> UnsubscribeResult:
    https, mailto = parse_list_unsubscribe(email.list_unsubscribe)
    if email.list_unsubscribe_one_click and https and _public_host(https[0]):
        send = post or _one_click_post
        send(https[0])
        return UnsubscribeResult("one_click", https[0])
    if https:
        return UnsubscribeResult("link", https[0])
    if mailto:
        return UnsubscribeResult("mailto", mailto[0])
    raise LookupError("This sender does not offer a way to unsubscribe.")


def _one_click_post(url: str) -> None:
    request = urllib.request.Request(
        url,
        data=b"List-Unsubscribe=One-Click",
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "MailPilot"},
    )
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=10) as response:  # noqa: S310 - https only, public hosts only
        if response.status >= 400:
            raise RuntimeError(f"The sender's unsubscribe server answered {response.status}.")


# --------------------------------------------------------------------------
# Rules: "Always do this", applied after every import
# --------------------------------------------------------------------------
def run_rules(db: Session, account_id: int, *, gmail=None, now: datetime | None = None) -> int:
    rules = list(db.scalars(select(CleanupRule).where(CleanupRule.account_id == account_id, CleanupRule.enabled.is_(True))))
    if not rules:
        return 0
    stamp = now or datetime.now(UTC)
    total = 0
    for rule in rules:
        cutoff = stamp - timedelta(days=rule.min_age_days)
        emails = [
            email for email in db.scalars(emails_for_key(db, account_id, rule.sender_key).where(Email.received_at < cutoff))
            if _needs_action(email, rule.action)
        ]
        if emails:
            result = apply_action(db, account_id, emails, rule.action, rule_id=rule.id, gmail=gmail)
            rule.applied_count += result.succeeded
            total += result.succeeded
        rule.last_run_at = stamp
    db.flush()
    return total
