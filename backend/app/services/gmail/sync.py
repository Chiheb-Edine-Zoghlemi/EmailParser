import logging
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from googleapiclient.errors import HttpError
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models import ActionHistory, Attachment, Email, MailThread, Sender, SyncState
from app.services.gmail.auth import gmail_client
from app.services.gmail.mime import ParsedMessage, parse_gmail_message
from app.services.jobs import job_runner

logger = logging.getLogger(__name__)
BatchCompleteCallback = Callable[[set[str]], None]


class GmailRateLimitError(RuntimeError):
    """Raised when Gmail continues enforcing a per-user rate limit after backoff."""


def _is_quota_rate_limit(error: HttpError) -> bool:
    status = getattr(error.resp, "status", None)
    if status == 429:
        return True
    if status != 403:
        return False
    content = getattr(error, "content", b"") or b""
    if isinstance(content, bytes):
        content = content.decode("utf-8", errors="replace")
    body = str(content).casefold()
    return "ratelimitexceeded" in body or "userratelimitexceeded" in body


def _execute(request):
    max_attempts = 6
    for attempt in range(max_attempts):
        try:
            return request.execute()
        except HttpError as exc:
            status = getattr(exc.resp, "status", None)
            rate_limited = _is_quota_rate_limit(exc)
            if status not in {429, 500, 502, 503, 504} and not rate_limited:
                raise
            if attempt == max_attempts - 1:
                if rate_limited:
                    raise GmailRateLimitError(
                        "Gmail's per-user request limit is still active. Sync progress is saved; wait a minute and retry."
                    ) from exc
                raise

            retry_after = 0.0
            try:
                retry_after = float(exc.resp.get("retry-after", 0))
            except (AttributeError, TypeError, ValueError):
                pass
            delay = max(retry_after, min(60.0, float(2 ** (attempt + 1))))
            delay += random.uniform(0, min(1.0, delay * 0.1))
            logger.warning("Gmail request rate limited; retrying in %.1f seconds (attempt %s/%s)", delay, attempt + 1, max_attempts)
            time.sleep(delay)


def _sync_state(db: Session, account_id: int) -> SyncState:
    """Import state of one account (SyncState.id equals the account id)."""
    state = db.get(SyncState, account_id)
    if state is None:
        state = SyncState(id=account_id, status="disconnected")
        db.add(state)
        db.flush()
    return state


def _email_query(gmail_id: str, account_id: int | None):
    """An email by Gmail id within one account (ids are unique per mailbox only)."""
    query = select(Email).where(Email.gmail_id == gmail_id)
    if account_id is not None:
        query = query.where(Email.account_id == account_id)
    return query


def _mailbox_total(gmail) -> int | None:
    """How many messages a full import will read: all mail minus Spam and Trash.

    The message list's resultSizeEstimate is unreliable (it often reports about
    201 however large the mailbox is), so count once from the profile and labels.
    """
    try:
        total = int(_execute(gmail.users().getProfile(userId="me")).get("messagesTotal") or 0)
        for label in ("SPAM", "TRASH"):
            total -= int(_execute(gmail.users().labels().get(userId="me", id=label)).get("messagesTotal") or 0)
    except Exception:
        logger.warning("Could not count the mailbox; showing Gmail's estimate instead", exc_info=True)
        return None
    return max(total, 0)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _trashed_by_cleanup(db: Session, email: Email) -> bool:
    """MailPilot moved this email to the trash and the action can still be undone."""
    return db.scalar(
        select(ActionHistory.id).where(
            ActionHistory.email_id == email.id,
            ActionHistory.action == "trash",
            ActionHistory.result == "completed",
            ActionHistory.undone_at.is_(None),
        ).limit(1)
    ) is not None


def _upsert_message(db: Session, parsed: ParsedMessage, generation: str | None = None, account_id: int | None = None) -> str:
    """Save one Gmail message. Returns "new", "updated", "removed", or "skipped"."""
    if "SPAM" in parsed.gmail_labels or "TRASH" in parsed.gmail_labels:
        existing = db.scalar(_email_query(parsed.gmail_id, account_id))
        if existing and _trashed_by_cleanup(db, existing):
            # Keep it (and its analysis) so Undo in Cleanup can restore it.
            existing.gmail_labels = parsed.gmail_labels
            existing.is_in_inbox = False
            existing.is_trashed = True
            if generation:
                existing.sync_generation = generation
            return "updated"
        if existing:
            db.delete(existing)
            return "removed"
        return "skipped"

    sender = None
    if parsed.sender_email:
        sender = db.scalar(select(Sender).where(Sender.email_address == parsed.sender_email))
        if sender is None:
            sender = Sender(email_address=parsed.sender_email, display_name=parsed.sender_name)
            db.add(sender)
            db.flush()
        elif parsed.sender_name and not sender.display_name:
            sender.display_name = parsed.sender_name

    thread = None
    if parsed.gmail_thread_id:
        thread_query = select(MailThread).where(MailThread.gmail_thread_id == parsed.gmail_thread_id)
        if account_id is not None:
            thread_query = thread_query.where(MailThread.account_id == account_id)
        thread = db.scalar(thread_query)
        if thread is None:
            thread = MailThread(gmail_thread_id=parsed.gmail_thread_id, account_id=account_id, subject=parsed.subject, message_count=0)
            db.add(thread)
            db.flush()

    email = db.scalar(_email_query(parsed.gmail_id, account_id))
    is_new = email is None
    if email is None:
        email = Email(gmail_id=parsed.gmail_id, account_id=account_id, sender_email=parsed.sender_email)
        db.add(email)

    email.thread = thread
    if account_id is not None:
        email.account_id = account_id
    email.sender = sender
    email.sender_id = sender.id if sender else None
    email.sender_email = parsed.sender_email
    email.sender_name = parsed.sender_name
    email.recipient = parsed.recipient
    email.subject = parsed.subject
    email.body_text = parsed.body_text
    email.body_html = parsed.body_html
    email.received_at = parsed.received_at
    email.snippet = parsed.snippet
    email.is_read = parsed.is_read
    email.is_in_inbox = parsed.is_in_inbox
    email.is_trashed = False
    # Only real files count; images shown inside the body do not.
    email.has_attachments = any(not attachment.is_inline for attachment in parsed.attachments)
    email.gmail_labels = parsed.gmail_labels
    email.content_hash = parsed.content_hash
    email.list_unsubscribe = parsed.list_unsubscribe
    email.list_unsubscribe_one_click = parsed.list_unsubscribe_one_click
    email.list_id = parsed.list_id
    if generation:
        email.sync_generation = generation

    if thread:
        if is_new:
            thread.message_count = (thread.message_count or 0) + 1
        existing_last = _utc(thread.last_message_at)
        existing_first = _utc(thread.first_message_at)
        if existing_first is None or parsed.received_at < existing_first:
            thread.first_message_at = parsed.received_at
        if existing_last is None or parsed.received_at > existing_last:
            thread.last_message_at = parsed.received_at
        if not thread.subject:
            thread.subject = parsed.subject

    if not is_new:
        email.attachments.clear()
    for attachment in parsed.attachments:
        email.attachments.append(
            Attachment(
                gmail_attachment_id=attachment.gmail_attachment_id,
                filename=attachment.filename,
                mime_type=attachment.mime_type,
                size_bytes=attachment.size_bytes,
                is_inline=attachment.is_inline,
            )
        )
    return "new" if is_new else "updated"


class GmailSyncService:
    def __init__(self, gmail=None, account_id: int = 1) -> None:
        self.gmail = gmail
        self.account_id = account_id
        # What this run did, for the job message and the account's status.
        self.counts = {"new": 0, "updated": 0, "removed": 0, "skipped": 0, "failed": 0}
        self.mode = "incremental"
        self.batch_size = max(1, min(get_settings().email_batch_size, 500))

    def _client(self):
        if self.gmail is None:
            self.gmail = gmail_client(self.account_id)
        return self.gmail

    def run(
        self,
        job_id: int,
        force_full: bool = False,
        continue_sync: bool = False,
        on_batch_complete: BatchCompleteCallback | None = None,
    ) -> None:
        gmail = self._client()
        if continue_sync:
            job_runner.set_progress(job_id, message="Continuing from the last saved Gmail batch")
        with SessionLocal() as db:
            state = _sync_state(db, self.account_id)
            should_resume_full = bool(state.full_sync_generation)
            resuming_incremental = bool(state.incremental_sync_start_history_id)
            # "Changes since last time" only works after one complete import.
            # A new account (even one with a saved history id) needs a full import.
            imported_before = bool(state.history_id) and state.last_successful_sync_at is not None
            db.commit()

        try:
            if force_full or should_resume_full or not (imported_before or resuming_incremental):
                self.mode = "full refresh" if force_full else "resume" if should_resume_full else "first import"
                logger.info("Account %s: starting %s", self.account_id, self.mode)
                self._full_sync(job_id, gmail, reset=force_full, on_batch_complete=on_batch_complete)
                return
            logger.info("Account %s: importing changes since the last import", self.account_id)

            try:
                self._incremental_sync(job_id, gmail, on_batch_complete=on_batch_complete)
            except HttpError as exc:
                if getattr(exc.resp, "status", None) != 404:
                    raise
                logger.info("Gmail history expired; starting a full resynchronization")
                self._full_sync(job_id, gmail, reset=True, on_batch_complete=on_batch_complete)
        except Exception:
            with SessionLocal() as db:
                state = _sync_state(db, self.account_id)
                state.status = "sync_incomplete"
                db.commit()
            raise

    def _full_sync(
        self,
        job_id: int,
        gmail,
        reset: bool,
        on_batch_complete: BatchCompleteCallback | None = None,
    ) -> None:
        with SessionLocal() as db:
            state = _sync_state(db, self.account_id)
            if reset:
                state.full_sync_generation = None
                state.full_sync_page_token = None
                state.full_sync_base_history_id = None
                state.incremental_sync_start_history_id = None
                state.incremental_sync_page_token = None
                state.incremental_sync_latest_history_id = None
                state.status = "syncing"
                db.commit()
            if not state.full_sync_generation:
                state.incremental_sync_start_history_id = None
                state.incremental_sync_page_token = None
                state.incremental_sync_latest_history_id = None
                state.full_sync_generation = str(uuid4())
                state.full_sync_page_token = None
                state.full_sync_base_history_id = None
                db.commit()
            if not state.full_sync_base_history_id:
                profile = _execute(gmail.users().getProfile(userId="me"))
                state.account_email = profile.get("emailAddress")
                state.full_sync_base_history_id = str(profile.get("historyId") or "") or None
            generation = state.full_sync_generation
            page_token = state.full_sync_page_token
            state.status = "syncing"
            db.commit()

        mailbox_total = _mailbox_total(gmail)
        with SessionLocal() as db:
            # A resumed import already saved part of the mailbox under this generation.
            already = int(db.scalar(
                select(func.count(Email.id)).where(Email.account_id == self.account_id, Email.sync_generation == generation)
            ) or 0)
        if mailbox_total is not None:
            job_runner.set_progress(
                job_id,
                total_delta=max(mailbox_total, already),
                completed_delta=already,
                message=f"Importing {mailbox_total:,} emails" + (f" ({already:,} already saved)" if already else ""),
            )
        estimate = 0
        try:
            while True:
                response = _execute(
                    gmail.users().messages().list(
                        userId="me",
                        includeSpamTrash=False,
                        maxResults=self.batch_size,
                        pageToken=page_token,
                    )
                )
                if mailbox_total is None:
                    estimate = max(estimate, int(response.get("resultSizeEstimate") or 0))
                    job_runner.set_progress(job_id, total_items=estimate, message=f"Found about {estimate:,} emails")
                message_refs = response.get("messages") or []
                details: list[dict] = []
                failed_page = 0
                deleted_ids: list[str] = []
                for item in message_refs:
                    try:
                        details.append(
                            _execute(
                                gmail.users().messages().get(
                                    userId="me", id=item["id"], format="full"
                                )
                            )
                        )
                    except HttpError as exc:
                        if getattr(exc.resp, "status", None) == 404:
                            deleted_ids.append(str(item["id"]))
                        elif _is_quota_rate_limit(exc):
                            raise
                        else:
                            failed_page += 1
                            logger.warning("Unable to fetch Gmail message %s: %s", item.get("id"), exc)

                next_token = response.get("nextPageToken")
                with SessionLocal() as db:
                    state = _sync_state(db, self.account_id)
                    for detail in details:
                        self.counts[_upsert_message(db, parse_gmail_message(detail), generation, self.account_id)] += 1
                    for gmail_id in deleted_ids:
                        existing = db.scalar(_email_query(gmail_id, self.account_id))
                        if existing:
                            db.delete(existing)
                            self.counts["removed"] += 1
                    # Keep the current page token if one or more message fetches
                    # failed, so Continue Sync retries this exact batch.
                    state.full_sync_page_token = page_token if failed_page else next_token
                    state.status = "sync_incomplete" if failed_page else "syncing"
                    db.commit()

                processed = len(details) + len(deleted_ids)
                already += processed
                self.counts["failed"] += failed_page
                logger.info("Account %s: saved a page of %s emails (%s failed)", self.account_id, processed, failed_page)
                job_runner.set_progress(
                    job_id,
                    failed_delta=failed_page,
                    completed_delta=processed,
                    message=f"Imported {already:,} of {mailbox_total:,} emails" if mailbox_total is not None else f"Imported {already:,} emails",
                )
                if on_batch_complete and details:
                    on_batch_complete({str(detail.get("id")) for detail in details if detail.get("id")})
                if failed_page:
                    job_runner.set_progress(job_id, message=f"Saved this batch; {failed_page} messages will retry when sync continues")
                    return
                if not next_token:
                    break
                # The next page token is saved, so a paused import continues here.
                job_runner.check_pause(job_id)
                page_token = next_token

            with SessionLocal() as db:
                state = _sync_state(db, self.account_id)
                # Only this account's emails: other mailboxes are untouched.
                # A full import never lists Trash, so keep emails MailPilot
                # trashed while their undo is still possible.
                undoable_trash = select(ActionHistory.email_id).where(
                    ActionHistory.action == "trash", ActionHistory.result == "completed",
                    ActionHistory.undone_at.is_(None), ActionHistory.email_id.is_not(None),
                )
                stale = db.execute(
                    delete(Email).where(
                        Email.account_id == self.account_id,
                        or_(Email.sync_generation.is_(None), Email.sync_generation != generation),
                        Email.id.not_in(undoable_trash),
                    )
                )
                self.counts["removed"] += stale.rowcount or 0
                state.history_id = state.full_sync_base_history_id
                state.status = "connected"
                state.last_successful_sync_at = datetime.now(UTC)
                state.full_sync_generation = None
                state.full_sync_page_token = None
                state.full_sync_base_history_id = None
                db.commit()
            job_runner.set_progress(job_id, message="Every email from this account is imported")
        except Exception:
            with SessionLocal() as db:
                state = _sync_state(db, self.account_id)
                state.status = "sync_incomplete"
                db.commit()
            raise

    def _incremental_sync(
        self,
        job_id: int,
        gmail,
        on_batch_complete: BatchCompleteCallback | None = None,
    ) -> None:
        with SessionLocal() as db:
            state = _sync_state(db, self.account_id)
            start_history_id = state.incremental_sync_start_history_id or state.history_id
            account_email = state.account_email
            if not start_history_id:
                db.commit()
                self._full_sync(job_id, gmail, reset=False, on_batch_complete=on_batch_complete)
                return
            if not state.incremental_sync_start_history_id:
                state.incremental_sync_start_history_id = str(start_history_id)
                state.incremental_sync_latest_history_id = str(start_history_id)
                state.incremental_sync_page_token = None
            page_token = state.incremental_sync_page_token
            latest_history_id = str(state.incremental_sync_latest_history_id or start_history_id)
            state.status = "syncing"
            db.commit()

        while True:
            response = _execute(
                gmail.users().history().list(
                    userId="me",
                    startHistoryId=start_history_id,
                    maxResults=500,
                    pageToken=page_token,
                )
            )
            latest_history_id = str(response.get("historyId") or latest_history_id)
            changed_ids: set[str] = set()
            deleted_ids: set[str] = set()
            for record in response.get("history") or []:
                for key in ("messagesAdded", "labelsAdded", "labelsRemoved"):
                    for change in record.get(key) or []:
                        message = change.get("message") or {}
                        if message.get("id"):
                            changed_ids.add(str(message["id"]))
                for change in record.get("messagesDeleted") or []:
                    message = change.get("message") or {}
                    if message.get("id"):
                        deleted_ids.add(str(message["id"]))
            changed_ids.difference_update(deleted_ids)

            details: list[dict] = []
            missing_ids: set[str] = set()
            failed = 0
            for gmail_id in changed_ids:
                try:
                    details.append(
                        _execute(gmail.users().messages().get(userId="me", id=gmail_id, format="full"))
                    )
                except HttpError as exc:
                    if getattr(exc.resp, "status", None) == 404:
                        missing_ids.add(gmail_id)
                    elif _is_quota_rate_limit(exc):
                        raise
                    else:
                        failed += 1
                        logger.warning("Unable to refresh changed Gmail message %s: %s", gmail_id, exc)

            next_token = response.get("nextPageToken")
            with SessionLocal() as db:
                for detail in details:
                    self.counts[_upsert_message(db, parse_gmail_message(detail), account_id=self.account_id)] += 1
                for gmail_id in deleted_ids | missing_ids:
                    existing = db.scalar(_email_query(gmail_id, self.account_id))
                    if existing:
                        db.delete(existing)
                        self.counts["removed"] += 1
                self.counts["failed"] += failed
                state = _sync_state(db, self.account_id)
                state.incremental_sync_latest_history_id = latest_history_id
                if failed:
                    # Retry this same History API page after successful rows have
                    # been committed; upserts are idempotent.
                    state.incremental_sync_page_token = page_token
                    state.status = "sync_incomplete"
                elif next_token:
                    state.incremental_sync_page_token = next_token
                    state.status = "syncing"
                else:
                    state.history_id = latest_history_id
                    state.account_email = account_email or state.account_email
                    state.last_successful_sync_at = datetime.now(UTC)
                    state.status = "connected"
                    state.incremental_sync_start_history_id = None
                    state.incremental_sync_page_token = None
                    state.incremental_sync_latest_history_id = None
                db.commit()

            processed = len(details) + len(deleted_ids) + len(missing_ids)
            job_runner.set_progress(
                job_id,
                total_delta=processed + failed,
                completed_delta=processed,
                failed_delta=failed,
                message=f"Updated {processed:,} changed emails",
            )
            if on_batch_complete and details:
                on_batch_complete({str(detail.get("id")) for detail in details if detail.get("id")})
            if failed:
                job_runner.set_progress(job_id, message=f"Saved this batch; {failed} messages will retry when sync continues")
                return
            if not next_token:
                break
            # The next page token is saved, so a paused import continues here.
            job_runner.check_pause(job_id)
            page_token = next_token
