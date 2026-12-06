from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, DocumentType

DEFAULT_CATEGORIES = (
    "SHOPPING", "FINANCE", "TRAVEL", "WORK", "CAREER", "GOVERNMENT", "INSURANCE", "HOUSING",
    "PERSONAL", "TECHNOLOGY", "EDUCATION", "SOCIAL", "MARKETING", "HEALTH", "OTHER",
)

DEFAULT_DOCUMENT_TYPES = (
    "INVOICE", "RECEIPT", "PAYMENT_CONFIRMATION", "BANK_STATEMENT", "TAX_DOCUMENT",
    "ORDER_CONFIRMATION", "DELIVERY_CONFIRMATION", "REFUND_CONFIRMATION", "FLIGHT_TICKET",
    "BOARDING_PASS", "HOTEL_CONFIRMATION", "INSURANCE_POLICY", "CONTRACT", "GOVERNMENT_DOCUMENT",
)


def _display_name(name: str) -> str:
    return name.replace("_", " ").title()


def _normalized_name(name: str) -> str:
    return " ".join(name.casefold().replace("_", " ").split())


def _in_account(column, account_id: int | None):
    return column.is_(None) if account_id is None else column == account_id


def seed_default_taxonomy(db: Session, account_id: int | None = None) -> None:
    """Give one account the starter categories and document types, keeping its own edits.

    Every Gmail account has its own knowledge, so this runs when an account is
    connected (and, for accounts connected earlier, in the migration that made
    knowledge per account).
    """
    for main_name in DEFAULT_CATEGORIES:
        normalized = _normalized_name(main_name)
        exists = db.scalar(
            select(Category.id).where(Category.normalized_name == normalized, _in_account(Category.account_id, account_id))
        )
        if exists is None:
            db.add(Category(
                name=_display_name(main_name),
                normalized_name=normalized,
                description=f"{_display_name(main_name)} email",
                category_type="main",
                status="active",
                account_id=account_id,
            ))
    for name in DEFAULT_DOCUMENT_TYPES:
        normalized = _normalized_name(name)
        exists = db.scalar(
            select(DocumentType.id).where(DocumentType.normalized_name == normalized, _in_account(DocumentType.account_id, account_id))
        )
        if exists is None:
            db.add(DocumentType(name=_display_name(name), normalized_name=normalized, account_id=account_id))
    db.flush()
