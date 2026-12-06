"""Find groups of old newsletters and promotions that are safe to clean up.

A candidate email is in the inbox, older than 30 days, analyzed, and either a
newsletter (it has List-Unsubscribe or List-Id headers) or in Gmail's
Promotions tab. Read and unread (ignored) emails both count. Emails are grouped
by the entity that sent them, or by sender address when no entity is known.

An email is protected, and never suggested, when it is starred or marked
important in Gmail, has a real attachment, needs an action or a reply, has
importance 60 or more, belongs to a category marked Protected, or has not been
analyzed yet.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Category, Classification, CleanupExclusion, CleanupProposal, Email, Entity
from app.models.models import email_categories, email_entities

MIN_GROUP_SIZE = 5
MIN_AGE_DAYS = 30
SNOOZE_DAYS = 90
RECENT_WINDOW = 40
PROTECTED_LABELS = {"STARRED": "starred", "IMPORTANT": "marked important in Gmail"}
OPEN_STATUSES = ("proposed", "awaiting_review")


def latest_classifications(db: Session, email_ids: list[int]) -> dict[int, Classification]:
    found: dict[int, Classification] = {}
    for offset in range(0, len(email_ids), 900):
        chunk = email_ids[offset:offset + 900]
        latest_ids = select(func.max(Classification.id)).where(Classification.email_id.in_(chunk)).group_by(Classification.email_id)
        for item in db.scalars(select(Classification).where(Classification.id.in_(latest_ids))):
            found[item.email_id] = item
    return found


def protected_category_emails(db: Session, email_ids: list[int]) -> set[int]:
    protected: set[int] = set()
    for offset in range(0, len(email_ids), 900):
        protected.update(db.scalars(
            select(email_categories.c.email_id)
            .join(Category, Category.id == email_categories.c.category_id)
            .where(Category.protected.is_(True), email_categories.c.email_id.in_(email_ids[offset:offset + 900]))
        ))
    return protected


def protection_reason(email: Email, classification: Classification | None, in_protected_category: bool) -> str | None:
    """Why an email must not be cleaned up, or None when it may be."""
    if classification is None:
        return "not analyzed yet"
    labels = {str(label).upper() for label in (email.gmail_labels or [])}
    for label, reason in PROTECTED_LABELS.items():
        if label in labels:
            return reason
    if email.has_attachments:
        return "has attachments"
    if classification.requires_action or classification.requires_reply:
        return "needs an action or reply"
    if classification.importance_score >= 60:
        return "important"
    if in_protected_category:
        return "in a protected category"
    return None


def is_newsletter(email: Email) -> bool:
    return bool(email.list_unsubscribe or email.list_id)


def is_promotion(email: Email) -> bool:
    return "CATEGORY_PROMOTIONS" in {str(label).upper() for label in (email.gmail_labels or [])}


def sender_entities(db: Session, email_ids: list[int]) -> dict[int, int]:
    """The entity that sent each email (when the AI identified one)."""
    found: dict[int, int] = {}
    for offset in range(0, len(email_ids), 900):
        for email_id, entity_id in db.execute(
            select(email_entities.c.email_id, email_entities.c.entity_id)
            .where(email_entities.c.is_primary.is_(True), email_entities.c.email_id.in_(email_ids[offset:offset + 900]))
        ):
            found.setdefault(email_id, entity_id)
    return found


def sender_key(email: Email, entity_id: int | None) -> str:
    return f"entity:{entity_id}" if entity_id else f"address:{(email.sender_email or '').strip().casefold()}"


def emails_for_key(db: Session, account_id: int | None, key: str):
    """A query for every email in the account that belongs to a sender key."""
    query = select(Email)
    if account_id is not None:
        query = query.where(Email.account_id == account_id)
    kind, _, value = key.partition(":")
    if kind == "entity":
        linked = select(email_entities.c.email_id).where(email_entities.c.entity_id == int(value), email_entities.c.is_primary.is_(True))
        return query.where(Email.id.in_(linked))
    return query.where(func.lower(Email.sender_email) == value)


@dataclass
class _Group:
    account_id: int | None
    key: str
    entity_id: int | None
    emails: list[Email] = field(default_factory=list)
    newsletter: int = 0


def find_candidates(db: Session, account_ids: list[int] | None = None, *, now: datetime | None = None) -> dict[tuple[int | None, str], _Group]:
    cutoff = (now or datetime.now(UTC)) - timedelta(days=MIN_AGE_DAYS)
    query = (
        select(Email)
        .where(Email.is_in_inbox.is_(True), Email.received_at.is_not(None), Email.received_at < cutoff)
        .options(selectinload(Email.categories))
    )
    if account_ids is not None:
        query = query.where(Email.account_id.in_(account_ids))
    emails = [email for email in db.scalars(query) if is_newsletter(email) or is_promotion(email)]
    ids = [email.id for email in emails]
    latest = latest_classifications(db, ids)
    protected_categories = protected_category_emails(db, ids)
    entities = sender_entities(db, ids)

    groups: dict[tuple[int | None, str], _Group] = {}
    for email in emails:
        if protection_reason(email, latest.get(email.id), email.id in protected_categories):
            continue
        entity_id = entities.get(email.id)
        key = sender_key(email, entity_id)
        group = groups.setdefault((email.account_id, key), _Group(email.account_id, key, entity_id))
        group.emails.append(email)
        group.newsletter += is_newsletter(email)
    return groups


def scan_archive_promotions(db: Session, account_ids: list[int] | None = None) -> dict[str, int]:
    """Create or refresh cleanup groups. Returns counts of created, updated, and expired groups."""
    now = datetime.now(UTC)
    groups = find_candidates(db, account_ids, now=now)
    excluded = {(account_id, key) for account_id, key in db.execute(select(CleanupExclusion.account_id, CleanupExclusion.sender_key))}
    open_query = select(CleanupProposal).where(CleanupProposal.status.in_((*OPEN_STATUSES, "snoozed")))
    if account_ids is not None:
        open_query = open_query.where(CleanupProposal.account_id.in_(account_ids))
    existing: dict[tuple[int | None, str], CleanupProposal] = {}
    counts = {"created": 0, "updated": 0, "expired": 0}
    for proposal in db.scalars(open_query):
        if proposal.sender_key is None:
            proposal.status = "expired"  # created by the old scan; replaced below
            counts["expired"] += 1
            continue
        existing[(proposal.account_id, proposal.sender_key)] = proposal

    entity_names = {
        entity_id: name
        for entity_id, name in db.execute(select(Entity.id, Entity.name).where(Entity.id.in_({g.entity_id for g in groups.values() if g.entity_id})))
    }
    for group_key, group in groups.items():
        proposal = existing.pop(group_key, None)
        if group_key in excluded or len(group.emails) < MIN_GROUP_SIZE:
            if proposal is not None and proposal.status != "snoozed":
                proposal.status = "expired"
                counts["expired"] += 1
            continue
        if proposal is not None and proposal.status == "snoozed":
            snoozed_until = proposal.snoozed_until
            if snoozed_until and snoozed_until.tzinfo is None:
                snoozed_until = snoozed_until.replace(tzinfo=UTC)
            if snoozed_until and snoozed_until > now:
                continue
            proposal.status = "proposed"
            proposal.snoozed_until = None
        newest = max(group.emails, key=lambda email: email.received_at)
        name = entity_names.get(group.entity_id) or (newest.sender_name or newest.sender_email or "Unknown sender").strip()
        kind = "newsletter" if group.newsletter * 2 >= len(group.emails) else "promotions"
        if proposal is None:
            proposal = CleanupProposal(account_id=group.account_id, sender_key=group.key, status="proposed", recommended_action="archive")
            db.add(proposal)
            counts["created"] += 1
        else:
            counts["updated"] += 1
        proposal.group_name = name[:200]
        proposal.entity_id = group.entity_id
        proposal.kind = kind
        proposal.reason = f"{len(group.emails)} old {kind} emails from {name}."
        proposal.emails = group.emails

    # Open groups whose sender no longer has candidates were handled elsewhere.
    for proposal in existing.values():
        if proposal.status in OPEN_STATUSES:
            proposal.status = "expired"
            counts["expired"] += 1
    db.commit()
    return counts
