from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select, true
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models import Attachment, Classification, ConceptAlias, Email, Entity, Keyword
from app.models.models import email_entities, email_keywords
from app.schemas.dashboard import (
    EntityCount,
    EntityDetailResponse,
    EntityDocument,
    EntityItem,
    EntityListResponse,
    EntityRecapResponse,
    EntitySender,
)
from app.services.knowledge.entity_recap import generate_entity_recap

router = APIRouter(prefix="/entities", tags=["entities"])


def _entity_rows(db: Session, entity_id: int | None = None, account_id: int | None = None):
    unread = func.coalesce(func.sum(case((Email.is_read.is_(False), 1), else_=0)), 0)
    statement = (
        select(
            Entity,
            func.count(Email.id),
            unread,
            func.max(Email.received_at),
            func.count(func.distinct(func.nullif(Email.sender_email, ""))),
            func.min(Email.received_at),
        )
        .outerjoin(email_entities, email_entities.c.entity_id == Entity.id)
        .outerjoin(Email, (Email.id == email_entities.c.email_id) & ((Email.account_id == account_id) if account_id is not None else true()))
        .group_by(Entity.id)
        .order_by(func.count(Email.id).desc(), Entity.name.asc())
    )
    if account_id is not None:
        # Entities belong to one mailbox; list that mailbox's own.
        statement = statement.where(Entity.account_id == account_id)
    if entity_id is not None:
        statement = statement.where(Entity.id == entity_id)
    return db.execute(statement).all()


def _aliases(db: Session, entity_ids: list[int]) -> dict[int, list[str]]:
    aliases: dict[int, list[str]] = {}
    if not entity_ids:
        return aliases
    for concept_id, alias in db.execute(
        select(ConceptAlias.concept_id, ConceptAlias.alias)
        .where(ConceptAlias.concept_type == "entity", ConceptAlias.concept_id.in_(entity_ids))
        .order_by(ConceptAlias.alias)
    ):
        aliases.setdefault(concept_id, []).append(alias)
    return aliases


def _item(row, aliases: dict[int, list[str]]) -> EntityItem:
    entity, email_count, unread_count, last_email_at, sender_count, _first = row
    return EntityItem(
        id=entity.id,
        name=entity.name,
        entity_type=entity.entity_type,
        description=entity.description,
        email_count=email_count,
        unread_count=unread_count,
        last_email_at=last_email_at,
        aliases=aliases.get(entity.id, []),
        sender_count=sender_count,
    )


def _recap(entity: Entity, email_count: int) -> EntityRecapResponse | None:
    if not entity.recap:
        return None
    return EntityRecapResponse(
        summary=entity.recap,
        reasons=entity.recap_reasons or [],
        generated_at=entity.recap_generated_at,
        email_count=entity.recap_email_count or 0,
        stale=(entity.recap_email_count or 0) != email_count,
    )


def _get_entity(db: Session, entity_id: int) -> Entity:
    entity = db.get(Entity, entity_id)
    if entity is None:
        raise HTTPException(status_code=404, detail="Entity not found")
    return entity


@router.get("", response_model=EntityListResponse, summary="List the companies, people, and organizations found in emails")
def list_entities(account_id: int | None = None, db: Session = Depends(get_db)) -> EntityListResponse:
    rows = _entity_rows(db, account_id=account_id)
    aliases = _aliases(db, [row[0].id for row in rows])
    return EntityListResponse(items=[_item(row, aliases) for row in rows])


@router.get("/{entity_id}", response_model=EntityDetailResponse, summary="Read one entity: senders, categories, documents, keywords, and recap")
def get_entity(entity_id: int, account_id: int | None = None, db: Session = Depends(get_db)) -> EntityDetailResponse:
    entity_row = db.get(Entity, entity_id)
    if entity_row is None or (account_id is not None and entity_row.account_id not in (None, account_id)):
        raise HTTPException(status_code=404, detail="Entity not found")
    # An entity belongs to one mailbox, so its counts, senders, and lists all
    # come from that mailbox's emails.
    account_id = entity_row.account_id
    rows = _entity_rows(db, entity_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Entity not found")
    entity = rows[0][0]
    item = _item(rows[0], _aliases(db, [entity_id]))
    linked = select(email_entities.c.email_id).where(email_entities.c.entity_id == entity_id)
    if account_id is not None:
        # Senders, categories, documents, and keywords from this mailbox only.
        linked = linked.join(Email, Email.id == email_entities.c.email_id).where(Email.account_id == account_id)

    sends_as = func.max(case((email_entities.c.is_primary.is_(True), 1), else_=0))
    senders = db.execute(
        select(Email.sender_email, func.max(Email.sender_name), func.count(Email.id), func.max(Email.received_at), sends_as)
        .join(email_entities, (email_entities.c.email_id == Email.id) & (email_entities.c.entity_id == entity_id))
        .where(Email.sender_email != "", Email.id.in_(linked))
        .group_by(Email.sender_email)
        .order_by(sends_as.desc(), func.count(Email.id).desc())
    ).all()

    latest_ids = (
        select(func.max(Classification.id))
        .where(Classification.email_id.in_(linked))
        .group_by(Classification.email_id)
    )

    def breakdown(column, *conditions) -> list[EntityCount]:
        counted = db.execute(
            select(column, func.count())
            .select_from(Classification)
            .join(Email, Email.id == Classification.email_id)
            .where(Classification.id.in_(latest_ids), column.is_not(None), column != "", *conditions)
            .group_by(column)
            .order_by(func.count().desc(), column)
        ).all()
        return [EntityCount(name=name, email_count=count) for name, count in counted]

    document_rows = db.execute(
        select(Email.id, Email.subject, Classification.document_type, Email.received_at)
        .join(Classification, Classification.email_id == Email.id)
        .where(
            Classification.id.in_(latest_ids),
            Email.has_attachments.is_(True),
            Classification.document_type.is_not(None),
            Classification.document_type != "",
        )
        .order_by(Email.received_at.desc().nullslast())
        .limit(100)
    ).all()
    filenames: dict[int, list[str]] = {}
    if document_rows:
        for email_id, filename in db.execute(
            select(Attachment.email_id, Attachment.filename)
            .where(Attachment.email_id.in_([row[0] for row in document_rows]))
            .order_by(Attachment.id)
        ):
            filenames.setdefault(email_id, []).append(filename or "Unnamed attachment")

    keywords = db.execute(
        select(Keyword.keyword, func.count(email_keywords.c.email_id))
        .join(email_keywords, email_keywords.c.keyword_id == Keyword.id)
        .where(email_keywords.c.email_id.in_(linked))
        .group_by(Keyword.id, Keyword.keyword)
        .order_by(func.count(email_keywords.c.email_id).desc(), Keyword.keyword)
        .limit(80)
    ).all()

    return EntityDetailResponse(
        **item.model_dump(),
        first_email_at=rows[0][5],
        senders=[
            EntitySender(email=email, name=name, email_count=count, last_email_at=last, sends_as_entity=bool(flag))
            for email, name, count, last, flag in senders
        ],
        categories=breakdown(Classification.main_category),
        document_types=breakdown(Classification.document_type, Email.has_attachments.is_(True)),
        documents=[
            EntityDocument(
                email_id=email_id, subject=subject or "(no subject)", document_type=document_type,
                received_at=received_at, attachments=filenames.get(email_id, []),
            )
            for email_id, subject, document_type, received_at in document_rows
        ],
        keywords=[EntityCount(name=name, email_count=count) for name, count in keywords],
        recap=_recap(entity, item.email_count),
    )


@router.post("/{entity_id}/recap", response_model=EntityRecapResponse, summary="Write or refresh the AI recap of why you get these emails")
def refresh_recap(entity_id: int, db: Session = Depends(get_db)) -> EntityRecapResponse:
    settings = get_settings()
    if not settings.gemini_api_key or not settings.gemini_model:
        raise HTTPException(status_code=409, detail="Configure GEMINI_API_KEY and GEMINI_MODEL in the backend environment first.")
    entity = _get_entity(db, entity_id)
    try:
        generate_entity_recap(db, entity)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini could not write the recap: {str(exc)[:200]}") from exc
    db.commit()
    return _recap(entity, entity.recap_email_count or 0)
