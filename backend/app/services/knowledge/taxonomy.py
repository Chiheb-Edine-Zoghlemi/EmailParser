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


def seed_default_taxonomy(db: Session) -> None:
    """Insert the starter taxonomy without overwriting user edits."""
    for main_name in DEFAULT_CATEGORIES:
        normalized = _normalized_name(main_name)
        parent = db.scalar(
            select(Category).where(Category.parent_id.is_(None), Category.normalized_name == normalized)
        )
        if parent is None:
            parent = Category(
                name=_display_name(main_name),
                normalized_name=normalized,
                description=f"{_display_name(main_name)} email",
                category_type="main",
                status="active",
            )
            db.add(parent)
            db.flush()
    for name in DEFAULT_DOCUMENT_TYPES:
        normalized = _normalized_name(name)
        exists = db.scalar(select(DocumentType.id).where(DocumentType.normalized_name == normalized))
        if exists is None:
            db.add(DocumentType(name=_display_name(name), normalized_name=normalized))
    db.flush()
