import re
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from googleapiclient.errors import HttpError
from sqlalchemy import Integer, func, or_, select, text
from sqlalchemy.orm import Session, aliased, selectinload

from app.database.session import get_db
from app.models import Attachment, Classification, Email, Entity, Keyword
from app.models.models import email_keywords
from app.schemas.dashboard import EmailDetailResponse, EmailFacetsResponse, EmailListItem, EmailSearchResponse, FacetItem
from app.services.gmail.attachments import SAFE_INLINE_TYPES, fetch_attachment
from app.services.gmail.auth import GmailAuthenticationError

router = APIRouter(prefix="/emails", tags=["emails"])


def _latest_classification():
    latest_ids = (
        select(Classification.email_id.label("email_id"), func.max(Classification.id).label("latest_id"))
        .group_by(Classification.email_id)
        .subquery()
    )
    latest = aliased(Classification)
    return latest_ids, latest


def _values(values: list[str] | None) -> list[str]:
    """Distinct, trimmed, case-folded filter values (empty strings dropped)."""
    return list(dict.fromkeys(value.strip().casefold() for value in values or [] if value and value.strip()))


def _search_statement(
    q: str | None,
    sender: str | None,
    category: list[str] | None,
    keyword: list[str] | None,
    document_type: list[str] | None,
    entity: int | None,
    account_id: int | None,
    unread: bool | None,
    has_attachments: bool | None,
    requires_action: bool | None,
    min_importance: int | None,
    min_urgency: int | None,
    date_from: datetime | None,
    date_to: datetime | None,
    sort: str,
    use_fts: bool,
):
    latest_ids, latest = _latest_classification()
    statement = (
        select(Email, latest)
        .outerjoin(latest_ids, latest_ids.c.email_id == Email.id)
        .outerjoin(latest, latest.id == latest_ids.c.latest_id)
        .options(selectinload(Email.keywords))
    )
    if q:
        if use_fts:
            terms = re.findall(r"[\w@.-]+", q, flags=re.UNICODE)
            if terms:
                fts_query = " AND ".join(f'"{term.replace(chr(34), chr(34) * 2)}"' for term in terms)
                fts_matches = text(
                    "SELECT rowid FROM emails_fts WHERE emails_fts MATCH :fts_query"
                ).bindparams(fts_query=fts_query).columns(rowid=Integer).subquery()
                statement = statement.where(Email.id.in_(select(fts_matches.c.rowid)))
            else:
                statement = statement.where(Email.id == -1)
        else:
            like = f"%{q.strip()}%"
            statement = statement.where(or_(
                Email.subject.ilike(like), Email.sender_email.ilike(like),
                Email.sender_name.ilike(like), Email.snippet.ilike(like), Email.body_text.ilike(like),
            ))
    if sender:
        like = f"%{sender.strip()}%"
        statement = statement.where(or_(Email.sender_email.ilike(like), Email.sender_name.ilike(like)))
    # Category, keyword, and document type are exact names picked from lists;
    # several values of one filter match any of them ("Travel" never matches
    # "Travel Insurance").
    if categories := _values(category):
        statement = statement.where(func.lower(latest.main_category).in_(categories))
    if keywords := _values(keyword):
        statement = statement.where(Email.keywords.any(func.lower(Keyword.keyword).in_(keywords)))
    if document_types := _values(document_type):
        statement = statement.where(func.lower(latest.document_type).in_(document_types))
    if entity is not None:
        statement = statement.where(Email.entities.any(Entity.id == entity))
    if account_id is not None:
        statement = statement.where(Email.account_id == account_id)
    statement = statement.where(Email.is_trashed.is_(False))
    if unread is not None:
        statement = statement.where(Email.is_read.is_(not unread))
    if has_attachments is not None:
        statement = statement.where(Email.has_attachments.is_(has_attachments))
    if requires_action is not None:
        statement = statement.where(latest.requires_action.is_(requires_action))
    if min_importance is not None:
        statement = statement.where(latest.importance_score >= min_importance)
    if min_urgency is not None:
        statement = statement.where(latest.urgency_score >= min_urgency)
    if date_from:
        statement = statement.where(Email.received_at >= date_from)
    if date_to:
        statement = statement.where(Email.received_at <= date_to)

    if sort == "oldest":
        statement = statement.order_by(Email.received_at.asc().nullslast(), Email.id.asc())
    elif sort == "importance":
        statement = statement.order_by(latest.importance_score.desc().nullslast(), Email.received_at.desc().nullslast())
    elif sort == "urgency":
        statement = statement.order_by(latest.urgency_score.desc().nullslast(), Email.received_at.desc().nullslast())
    else:
        statement = statement.order_by(Email.received_at.desc().nullslast(), Email.id.desc())
    return statement


def _list_item(email: Email, classification: Classification | None) -> EmailListItem:
    return EmailListItem(
        id=email.id,
        gmail_id=email.gmail_id,
        sender_name=email.sender_name,
        sender_email=email.sender_email,
        subject=email.subject or "(no subject)",
        preview=email.snippet or re.sub(r"\s+", " ", email.body_text).strip()[:220],
        received_at=email.received_at,
        is_read=email.is_read,
        has_attachments=email.has_attachments,
        main_category=classification.main_category if classification else None,
        document_type=classification.document_type if classification else None,
        keywords=[keyword.keyword for keyword in email.keywords],
        importance_score=classification.importance_score if classification else 0,
        urgency_score=classification.urgency_score if classification else 0,
        requires_action=classification.requires_action if classification else False,
        requires_reply=classification.requires_reply if classification else False,
    )


@router.get("", response_model=EmailSearchResponse, summary="Search and filter the local email archive")
def search_emails(
    q: str | None = Query(default=None, max_length=200),
    sender: str | None = Query(default=None, max_length=320),
    category: list[str] | None = Query(default=None, max_length=50, description="Exact category names; repeat for several"),
    keyword: list[str] | None = Query(default=None, max_length=50, description="Exact keyword names; repeat for several"),
    document_type: list[str] | None = Query(default=None, max_length=50, description="Exact document types; repeat for several"),
    entity: int | None = Query(default=None, ge=1),
    account_id: int | None = Query(default=None, ge=1),
    unread: bool | None = None,
    has_attachments: bool | None = None,
    requires_action: bool | None = None,
    min_importance: int | None = Query(default=None, ge=0, le=100),
    min_urgency: int | None = Query(default=None, ge=0, le=100),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    sort: str = Query(default="newest", pattern="^(newest|oldest|importance|urgency)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> EmailSearchResponse:
    def execute(use_fts: bool):
        statement = _search_statement(
            q, sender, category, keyword, document_type, entity, account_id, unread, has_attachments, requires_action,
            min_importance, min_urgency, date_from, date_to, sort, use_fts,
        )
        count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
        total = int(db.scalar(count_statement) or 0)
        rows = db.execute(statement.offset((page - 1) * page_size).limit(page_size)).all()
        return total, rows

    try:
        total, rows = execute(use_fts=bool(q and q.strip()))
    except Exception as exc:
        # Minimal SQLite test databases or non-SQLite deployments may not have FTS5.
        if not (q and q.strip()) or "fts" not in str(exc).casefold():
            raise
        db.rollback()
        total, rows = execute(use_fts=False)

    return EmailSearchResponse(
        items=[_list_item(email, classification) for email, classification in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/facets", response_model=EmailFacetsResponse, summary="Categories, keywords, and document types used in one account")
def email_facets(account_id: int | None = Query(default=None, ge=1), db: Session = Depends(get_db)) -> EmailFacetsResponse:
    """The values the email filters can pick from, with their email counts."""
    latest_ids, latest = _latest_classification()
    in_account = ((Email.account_id == account_id) if account_id is not None else Email.id.is_not(None)) & Email.is_trashed.is_(False)

    def latest_counts(column, *conditions) -> list[FacetItem]:
        rows = db.execute(
            select(column, func.count(Email.id))
            .select_from(Email)
            .join(latest_ids, latest_ids.c.email_id == Email.id)
            .join(latest, latest.id == latest_ids.c.latest_id)
            .where(column.is_not(None), column != "", in_account, *conditions)
            .group_by(column)
            .order_by(func.count(Email.id).desc(), column)
        ).all()
        return [FacetItem(name=name, email_count=count) for name, count in rows]

    keyword_rows = db.execute(
        select(Keyword.keyword, func.count(Email.id))
        .join(email_keywords, email_keywords.c.keyword_id == Keyword.id)
        .join(Email, Email.id == email_keywords.c.email_id)
        .where(in_account)
        .group_by(Keyword.id, Keyword.keyword)
        .order_by(func.count(Email.id).desc(), Keyword.keyword)
    ).all()
    return EmailFacetsResponse(
        categories=latest_counts(latest.main_category),
        keywords=[FacetItem(name=name, email_count=count) for name, count in keyword_rows],
        document_types=latest_counts(latest.document_type),
    )


@router.get("/{email_id}", response_model=EmailDetailResponse, summary="Read one local email and its classification history")
def get_email(email_id: int, db: Session = Depends(get_db)) -> EmailDetailResponse:
    email = db.scalar(
        select(Email)
        .where(Email.id == email_id)
        .options(
            selectinload(Email.keywords),
            selectinload(Email.attachments),
            selectinload(Email.classifications),
            selectinload(Email.thread),
            selectinload(Email.entities),
        )
    )
    if email is None:
        raise HTTPException(status_code=404, detail="Email not found")

    history = sorted(email.classifications, key=lambda item: item.id, reverse=True)
    latest = history[0] if history else None
    return EmailDetailResponse(
        **_list_item(email, latest).model_dump(),
        thread_id=email.thread.gmail_thread_id if email.thread else None,
        recipient=email.recipient,
        body_text=email.body_text,
        body_html=email.body_html or "",
        gmail_labels=email.gmail_labels or [],
        attachments=[
            {
                "id": item.id, "filename": item.filename, "mime_type": item.mime_type,
                "size_bytes": item.size_bytes, "is_inline": item.is_inline,
            }
            for item in email.attachments
        ],
        summary=latest.summary if latest else None,
        reasoning=latest.reasoning if latest else None,
        recommendation=latest.recommendation if latest else None,
        confidence=latest.confidence if latest else None,
        deadline=latest.deadline if latest else None,
        extracted_data=latest.extracted_data or {} if latest else {},
        entities=[
            {"id": item.id, "name": item.name, "entity_type": item.entity_type}
            for item in sorted(email.entities, key=lambda entity: entity.name.casefold())
        ],
        classification_history=[
            {
                "id": item.id,
                "main_category": item.main_category,
                "document_type": item.document_type,
                "importance_score": item.importance_score,
                "urgency_score": item.urgency_score,
                "requires_action": item.requires_action,
                "requires_reply": item.requires_reply,
                "created_at": item.created_at,
                "ai_model": item.ai_model,
            }
            for item in history
        ],
    )


@router.get(
    "/{email_id}/attachments/{attachment_id}",
    summary="Open or download an attachment (fetched from Gmail on demand)",
    response_class=Response,
)
def get_attachment(email_id: int, attachment_id: int, download: bool = False, db: Session = Depends(get_db)) -> Response:
    attachment = db.get(Attachment, attachment_id)
    if attachment is None or attachment.email_id != email_id:
        raise HTTPException(status_code=404, detail="Attachment not found")
    email = db.scalar(select(Email).where(Email.id == email_id).options(selectinload(Email.attachments)))
    try:
        content = fetch_attachment(email, attachment)
    except GmailAuthenticationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HttpError as exc:
        raise HTTPException(status_code=502, detail="Gmail could not return this attachment. Try again later.") from exc

    media_type = (attachment.mime_type or "application/octet-stream").split(";")[0].strip().lower()
    inline = not download and media_type in SAFE_INLINE_TYPES
    filename = attachment.filename or "attachment"
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", filename) or "attachment"
    headers = {
        # RFC 6266: a plain ASCII fallback plus the exact UTF-8 name.
        "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=300",
    }
    if inline and media_type != "application/pdf":
        # Images and text open in a sandbox with no scripts. PDFs use the
        # browser's own viewer, which a sandbox would block.
        headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox"
    return Response(content=content, media_type=media_type if inline else "application/octet-stream", headers=headers)
