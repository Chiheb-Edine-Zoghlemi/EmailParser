from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from app.database.session import get_db
from app.models import Classification, Email, Keyword
from app.models.models import email_keywords
from app.schemas.dashboard import ExplorerItem, ExplorerResponse

router = APIRouter(prefix="/explorers", tags=["explorers"])


def _latest_classifications():
    latest_ids = (
        select(Classification.email_id.label("email_id"), func.max(Classification.id).label("latest_id"))
        .group_by(Classification.email_id)
        .subquery()
    )
    latest = aliased(Classification)
    return latest_ids, latest


@router.get("/{kind}", response_model=ExplorerResponse, summary="Summarize archive categories, keywords, senders, or documents")
def get_explorer(
    kind: Literal["categories", "keywords", "senders", "documents"],
    db: Session = Depends(get_db),
) -> ExplorerResponse:
    unread_count = func.coalesce(func.sum(case((Email.is_read.is_(False), 1), else_=0)), 0)

    if kind == "categories":
        latest_ids, latest = _latest_classifications()
        rows = db.execute(
            select(
                latest.main_category.label("key"), latest.main_category.label("name"),
                func.count(Email.id).label("total_emails"), unread_count.label("unread_emails"),
            )
            .select_from(Email)
            .join(latest_ids, latest_ids.c.email_id == Email.id)
            .join(latest, latest.id == latest_ids.c.latest_id)
            .where(latest.main_category.is_not(None), latest.main_category != "")
            .group_by(latest.main_category)
            .order_by(func.count(Email.id).desc(), latest.main_category.asc())
        ).all()
    elif kind == "keywords":
        rows = db.execute(
            select(
                Keyword.keyword.label("key"), Keyword.keyword.label("name"),
                func.count(Email.id).label("total_emails"), unread_count.label("unread_emails"),
            )
            .select_from(Keyword)
            .join(email_keywords, email_keywords.c.keyword_id == Keyword.id)
            .join(Email, Email.id == email_keywords.c.email_id)
            .group_by(Keyword.id, Keyword.keyword)
            .order_by(func.count(Email.id).desc(), Keyword.keyword.asc())
        ).all()
    elif kind == "senders":
        display_name = func.coalesce(func.nullif(func.max(Email.sender_name), ""), Email.sender_email)
        rows = db.execute(
            select(
                Email.sender_email.label("key"), display_name.label("name"),
                func.count(Email.id).label("total_emails"), unread_count.label("unread_emails"),
            )
            .where(Email.sender_email.is_not(None), Email.sender_email != "")
            .group_by(Email.sender_email)
            .order_by(func.count(Email.id).desc(), Email.sender_email.asc())
        ).all()
    else:
        # Documents: emails that carry attachments, grouped by what kind of
        # document they are (invoice, receipt, flight ticket, contract, ...).
        latest_ids, latest = _latest_classifications()
        rows = db.execute(
            select(
                latest.document_type.label("key"), latest.document_type.label("name"),
                func.count(Email.id).label("total_emails"), unread_count.label("unread_emails"),
            )
            .select_from(Email)
            .join(latest_ids, latest_ids.c.email_id == Email.id)
            .join(latest, latest.id == latest_ids.c.latest_id)
            .where(Email.has_attachments.is_(True), latest.document_type.is_not(None), latest.document_type != "")
            .group_by(latest.document_type)
            .order_by(func.count(Email.id).desc(), latest.document_type.asc())
        ).all()

    return ExplorerResponse(
        kind=kind,
        items=[ExplorerItem(key=row.key, name=row.name, total_emails=row.total_emails, unread_emails=row.unread_emails) for row in rows],
    )
