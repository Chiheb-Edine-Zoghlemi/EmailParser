from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.models import Classification, CleanupProposal, Email

MIN_GROUP_SIZE = 5
MIN_AGE_DAYS = 30
PROTECTED_CATEGORY_TERMS = (
    "personal", "professional", "work", "important", "finance", "financial", "bank", "payment", "invoice",
    "legal", "government", "immigration", "insurance", "medical", "health", "travel",
)


def _latest_classification():
    latest_ids = (
        select(Classification.email_id.label("email_id"), func.max(Classification.id).label("latest_id"))
        .group_by(Classification.email_id)
        .subquery()
    )
    latest = aliased(Classification)
    return latest_ids, latest


def is_protected_email(classification: Classification | None) -> bool:
    if classification is None:
        return True
    category = (classification.main_category or "").casefold()
    return classification.importance_score >= 60 or any(term in category for term in PROTECTED_CATEGORY_TERMS)


def scan_archive_promotions(db: Session) -> int:
    """Create reviewable archive suggestions from older, read Promotions messages."""
    cutoff = datetime.now(UTC) - timedelta(days=MIN_AGE_DAYS)
    latest_ids, latest = _latest_classification()
    rows = db.execute(
        select(Email, latest)
        .outerjoin(latest_ids, latest_ids.c.email_id == Email.id)
        .outerjoin(latest, latest.id == latest_ids.c.latest_id)
        .where(Email.is_in_inbox.is_(True), Email.is_read.is_(True), Email.received_at.is_not(None), Email.received_at < cutoff)
        .order_by(Email.sender_email.asc(), Email.received_at.desc())
        .execution_options(yield_per=500)
    )
    # One group per mailbox and sender, so archiving uses the right account.
    grouped: dict[tuple[int | None, str], list[Email]] = defaultdict(list)
    sender_names: dict[tuple[int | None, str], str] = {}
    for email, classification in rows:
        labels = {str(label).upper() for label in (email.gmail_labels or [])}
        if "CATEGORY_PROMOTIONS" not in labels or is_protected_email(classification):
            continue
        sender_key = (email.sender_email or "").strip().casefold()
        if not sender_key:
            continue
        grouped[(email.account_id, sender_key)].append(email)
        sender_names.setdefault((email.account_id, sender_key), (email.sender_name or email.sender_email).strip())

    existing_names = set(db.execute(select(CleanupProposal.account_id, CleanupProposal.group_name)).tuples())
    created = 0
    for (account_id, sender_email), emails in grouped.items():
        if len(emails) < MIN_GROUP_SIZE:
            continue
        display_name = sender_names[(account_id, sender_email)]
        group_name = f"{display_name} · Promotions"
        if (account_id, group_name) in existing_names:
            continue
        proposal = CleanupProposal(
            group_name=group_name,
            reason=(
                f"{len(emails)} read messages from this sender are labeled Promotions, are older than "
                f"{MIN_AGE_DAYS} days, and are not in a protected category. Review the group before archiving."
            ),
            recommended_action="archive",
            confidence=None,
            status="proposed",
            account_id=account_id,
            emails=emails,
        )
        db.add(proposal)
        existing_names.add((account_id, group_name))
        created += 1
    if created:
        db.commit()
    return created
