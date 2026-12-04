from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Classification, ConceptAlias, Email, Entity
from app.models.models import email_entities
from app.schemas.dashboard import (
    EntityCount,
    EntityDetailResponse,
    EntityItem,
    EntityListResponse,
    EntitySender,
)

router = APIRouter(prefix="/entities", tags=["entities"])


def _entity_rows(db: Session, entity_id: int | None = None):
    unread = func.coalesce(func.sum(case((Email.is_read.is_(False), 1), else_=0)), 0)
    statement = (
        select(Entity, func.count(Email.id), unread, func.max(Email.received_at))
        .outerjoin(email_entities, email_entities.c.entity_id == Entity.id)
        .outerjoin(Email, Email.id == email_entities.c.email_id)
        .group_by(Entity.id)
        .order_by(func.count(Email.id).desc(), Entity.name.asc())
    )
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
    entity, email_count, unread_count, last_email_at = row
    return EntityItem(
        id=entity.id,
        name=entity.name,
        entity_type=entity.entity_type,
        description=entity.description,
        email_count=email_count,
        unread_count=unread_count,
        last_email_at=last_email_at,
        aliases=aliases.get(entity.id, []),
    )


@router.get("", response_model=EntityListResponse, summary="List the companies, people, and organizations found in emails")
def list_entities(db: Session = Depends(get_db)) -> EntityListResponse:
    rows = _entity_rows(db)
    aliases = _aliases(db, [row[0].id for row in rows])
    return EntityListResponse(items=[_item(row, aliases) for row in rows])


@router.get("/{entity_id}", response_model=EntityDetailResponse, summary="Read one entity with its main senders and topics")
def get_entity(entity_id: int, db: Session = Depends(get_db)) -> EntityDetailResponse:
    rows = _entity_rows(db, entity_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Entity not found")
    item = _item(rows[0], _aliases(db, [entity_id]))

    linked = select(email_entities.c.email_id).where(email_entities.c.entity_id == entity_id)
    senders = db.execute(
        select(Email.sender_email, func.max(Email.sender_name), func.count(Email.id))
        .where(Email.id.in_(linked), Email.sender_email != "")
        .group_by(Email.sender_email)
        .order_by(func.count(Email.id).desc())
        .limit(5)
    ).all()

    latest_ids = (
        select(func.max(Classification.id))
        .where(Classification.email_id.in_(linked))
        .group_by(Classification.email_id)
    )

    def breakdown(column) -> list[EntityCount]:
        rows = db.execute(
            select(column, func.count())
            .where(Classification.id.in_(latest_ids), column.is_not(None), column != "")
            .group_by(column)
            .order_by(func.count().desc())
            .limit(6)
        ).all()
        return [EntityCount(name=name, email_count=count) for name, count in rows]

    return EntityDetailResponse(
        **item.model_dump(),
        top_senders=[EntitySender(email=email, name=name, email_count=count) for email, name, count in senders],
        categories=breakdown(Classification.main_category),
        document_types=breakdown(Classification.document_type),
    )
