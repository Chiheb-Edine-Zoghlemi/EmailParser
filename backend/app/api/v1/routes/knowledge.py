from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import (
    Category,
    Classification,
    ConceptAlias,
    DocumentType,
    Entity,
    Email,
    KnowledgeCandidate,
    KnowledgeHistory,
    KnowledgeRelationship,
    Keyword,
)
from app.models.models import email_categories, email_keywords
from app.schemas.ai import ReviewCandidateRequest
from app.schemas.dashboard import (
    KnowledgeCandidateResponse,
    KnowledgeConceptCreate,
    KnowledgeConceptResponse,
    KnowledgeConceptUpdate,
    KnowledgeSummaryResponse,
)
from app.services.knowledge.resolver import normalize_concept

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _count(db: Session, statement) -> int:
    return int(db.scalar(statement) or 0)


@router.get("/summary", response_model=KnowledgeSummaryResponse, summary="Summarize the local knowledge base")
def knowledge_summary(db: Session = Depends(get_db)) -> KnowledgeSummaryResponse:
    pending = _count(
        db,
        select(func.count(KnowledgeCandidate.id)).where(KnowledgeCandidate.status == "pending_review"),
    )
    recent = db.scalars(
        select(KnowledgeCandidate).order_by(KnowledgeCandidate.created_at.desc()).limit(8)
    ).all()
    return KnowledgeSummaryResponse(
        category_count=_count(db, select(func.count(Category.id))),
        entity_count=_count(db, select(func.count(Entity.id))),
        keyword_count=_count(db, select(func.count(Keyword.id))),
        document_type_count=_count(db, select(func.count(DocumentType.id))),
        pending_review_count=pending,
        new_discoveries_count=_count(db, select(func.count(KnowledgeCandidate.id))),
        recent_candidates=[KnowledgeCandidateResponse.model_validate(candidate) for candidate in recent],
    )


@router.get("/candidates", response_model=list[KnowledgeCandidateResponse], summary="List knowledge review candidates")
def list_candidates(
    status_filter: str = "pending_review",
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[KnowledgeCandidateResponse]:
    limit = min(max(limit, 1), 250)
    query = select(KnowledgeCandidate).order_by(KnowledgeCandidate.created_at.desc()).limit(limit)
    if status_filter != "all":
        query = query.where(KnowledgeCandidate.status == status_filter)
    candidates = db.scalars(query).all()
    return [KnowledgeCandidateResponse.model_validate(candidate) for candidate in candidates]


def _concept_model(concept_type: str):
    if concept_type == "main_category":
        return Category
    return {
        "entity": Entity,
        "keyword": Keyword,
        "document_type": DocumentType,
    }.get(concept_type)


def _concept_name(concept) -> str:
    return getattr(concept, "name", None) or getattr(concept, "keyword", "")


def _editable_model(section: str):
    return {"categories": Category, "keywords": Keyword, "documents": DocumentType}.get(section)


def _concept_normalized(concept, model) -> str:
    return concept.normalized_keyword if model is Keyword else concept.normalized_name


def _concept_display(concept, model) -> str:
    return concept.keyword if model is Keyword else concept.name


@router.get("/concepts", response_model=dict[str, list[KnowledgeConceptResponse]], summary="List editable knowledge concepts")
def list_concepts(db: Session = Depends(get_db)) -> dict[str, list[KnowledgeConceptResponse]]:
    result: dict[str, list[KnowledgeConceptResponse]] = {}
    document_usage: dict[str, set[int]] = {}
    for email_id, name in db.execute(
        select(Classification.email_id, Classification.document_type).where(Classification.document_type.is_not(None))
    ):
        if name:
            document_usage.setdefault(normalize_concept(name), set()).add(email_id)
    for section, model in (("categories", Category), ("keywords", Keyword), ("documents", DocumentType)):
        concepts = db.scalars(select(model).order_by(model.name if model is not Keyword else model.keyword)).all()
        section_items: list[KnowledgeConceptResponse] = []
        for concept in concepts:
            if model is Category:
                email_count = _count(
                    db,
                    select(func.count(email_categories.c.email_id)).where(email_categories.c.category_id == concept.id),
                )
            elif model is Keyword:
                email_count = _count(
                    db,
                    select(func.count(email_keywords.c.email_id)).where(email_keywords.c.keyword_id == concept.id),
                )
            else:
                email_count = len(document_usage.get(concept.normalized_name, set()))
            section_items.append(
                KnowledgeConceptResponse(
                    id=concept.id,
                    name=_concept_display(concept, model),
                    description=concept.description,
                    email_count=email_count,
                )
            )
        result[section] = section_items
    return result


@router.post("/concepts/{section}", response_model=KnowledgeConceptResponse, status_code=201, summary="Add a knowledge concept")
def create_concept(
    section: str,
    request: KnowledgeConceptCreate,
    db: Session = Depends(get_db),
) -> KnowledgeConceptResponse:
    model = _editable_model(section)
    if model is None:
        raise HTTPException(status_code=404, detail="Unknown knowledge concept group")
    name = request.name.strip()
    normalized = normalize_concept(name)
    if not normalized:
        raise HTTPException(status_code=422, detail="Enter a concept name containing letters or numbers")
    max_length = 120 if model is DocumentType else 100
    if len(name) > max_length:
        raise HTTPException(status_code=422, detail=f"Concept names in this group can be at most {max_length} characters")
    normalized_column = model.normalized_keyword if model is Keyword else model.normalized_name
    if db.scalar(select(model.id).where(normalized_column == normalized).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="That concept already exists")
    if model is Category:
        concept = Category(name=name, normalized_name=normalized, description=request.description, category_type="main", status="active")
        history_type = "main_category"
    elif model is Keyword:
        concept = Keyword(keyword=name, normalized_keyword=normalized, description=request.description)
        history_type = "keyword"
    else:
        concept = DocumentType(name=name, normalized_name=normalized, description=request.description)
        history_type = "document_type"
    db.add(concept)
    db.flush()
    db.add(
        KnowledgeHistory(
            concept_type=history_type,
            concept_id=concept.id,
            action="created_by_user",
            new_value=name,
            reason="Added manually in the Knowledge center.",
        )
    )
    db.commit()
    return KnowledgeConceptResponse(id=concept.id, name=name, description=concept.description, email_count=0)


@router.patch("/concepts/{section}/{concept_id}", response_model=KnowledgeConceptResponse, summary="Edit a knowledge concept")
def update_concept(
    section: str,
    concept_id: int,
    request: KnowledgeConceptUpdate,
    db: Session = Depends(get_db),
) -> KnowledgeConceptResponse:
    model = _editable_model(section)
    if model is None:
        raise HTTPException(status_code=404, detail="Unknown knowledge concept group")
    concept = db.get(model, concept_id)
    if concept is None:
        raise HTTPException(status_code=404, detail="Knowledge concept not found")
    old_name = _concept_display(concept, model)
    new_name = request.name.strip() if request.name is not None else old_name
    normalized = normalize_concept(new_name)
    if not normalized:
        raise HTTPException(status_code=422, detail="Enter a concept name containing letters or numbers")
    max_length = 120 if model is DocumentType else 100
    if len(new_name) > max_length:
        raise HTTPException(status_code=422, detail=f"Concept names in this group can be at most {max_length} characters")
    normalized_column = model.normalized_keyword if model is Keyword else model.normalized_name
    duplicate = db.scalar(
        select(model.id).where(normalized_column == normalized, model.id != concept.id).limit(1)
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Another concept already uses that name")

    concept_type = "main_category" if model is Category else "keyword" if model is Keyword else "document_type"
    if new_name != old_name:
        prior_aliases = db.scalars(
            select(ConceptAlias.alias).where(
                ConceptAlias.concept_type == concept_type,
                ConceptAlias.concept_id == concept.id,
            )
        ).all()
        if model is Keyword:
            concept.keyword = new_name
            concept.normalized_keyword = normalized
        else:
            concept.name = new_name
            concept.normalized_name = normalized
        old_alias = db.scalar(
            select(ConceptAlias.id).where(
                ConceptAlias.concept_type == concept_type,
                ConceptAlias.concept_id == concept.id,
                func.lower(ConceptAlias.alias) == old_name.casefold(),
            ).limit(1)
        )
        if old_alias is None:
            db.add(ConceptAlias(concept_type=concept_type, concept_id=concept.id, alias=old_name, source="user", confidence=1.0))
        if model is Category:
            db.execute(
                update(Classification)
                .where(Classification.main_category.in_({old_name, *prior_aliases}))
                .values(main_category=new_name)
            )
        elif model is DocumentType:
            db.execute(
                update(Classification)
                .where(Classification.document_type.in_({old_name, *prior_aliases}))
                .values(document_type=new_name)
            )
        db.add(
            KnowledgeHistory(
                concept_type=concept_type,
                concept_id=concept.id,
                action="renamed_by_user",
                previous_value=old_name,
                new_value=new_name,
                reason="Edited in the Knowledge center.",
            )
        )
    if "description" in request.model_fields_set:
        concept.description = request.description
    db.commit()
    db.refresh(concept)
    return KnowledgeConceptResponse(
        id=concept.id,
        name=_concept_display(concept, model),
        description=concept.description,
        email_count=len(concept.emails) if model in {Category, Keyword} else _count(
            db,
            select(func.count(func.distinct(Classification.email_id))).where(
                Classification.document_type == _concept_display(concept, model)
            ),
        ),
    )


@router.delete("/concepts/{section}/{concept_id}", summary="Remove a concept from the knowledge base and related emails")
def delete_concept(section: str, concept_id: int, db: Session = Depends(get_db)) -> dict[str, int | str]:
    model = _editable_model(section)
    if model is None:
        raise HTTPException(status_code=404, detail="Unknown knowledge concept group")
    concept = db.get(model, concept_id)
    if concept is None:
        raise HTTPException(status_code=404, detail="Knowledge concept not found")
    name = _concept_display(concept, model)
    concept_type = "main_category" if model is Category else "keyword" if model is Keyword else "document_type"
    aliases = db.scalars(
        select(ConceptAlias.alias).where(
            ConceptAlias.concept_type == concept_type,
            ConceptAlias.concept_id == concept.id,
        )
    ).all()
    previous_names = {name, *aliases}
    affected_email_ids = {email.id for email in concept.emails} if model in {Category, Keyword} else set()
    if model in {Category, Keyword}:
        concept.emails.clear()
    classification_field = Classification.main_category if model is Category else (
        Classification.document_type if model is DocumentType else None
    )
    if classification_field is not None:
        affected_email_ids.update(
            db.scalars(select(Classification.email_id).where(classification_field.in_(previous_names))).all()
        )
    if classification_field is not None:
        db.execute(update(Classification).where(classification_field.in_(previous_names)).values({classification_field.key: None}))
    db.execute(
        delete(ConceptAlias).where(ConceptAlias.concept_type == concept_type, ConceptAlias.concept_id == concept.id)
    )
    db.execute(
        delete(KnowledgeRelationship).where(
            ((KnowledgeRelationship.source_concept_type == concept_type) & (KnowledgeRelationship.source_concept_id == concept.id))
            | ((KnowledgeRelationship.target_concept_type == concept_type) & (KnowledgeRelationship.target_concept_id == concept.id))
        )
    )
    db.execute(
        update(KnowledgeCandidate)
        .where(KnowledgeCandidate.concept_type == concept_type, KnowledgeCandidate.proposed_match_id == concept.id)
        .values(proposed_match_id=None)
    )
    db.add(
        KnowledgeHistory(
            concept_type=concept_type,
            concept_id=concept.id,
            action="deleted_by_user",
            previous_value=name,
            reason=f"Removed from the Knowledge center; detached from {len(affected_email_ids):,} emails.",
        )
    )
    db.delete(concept)
    db.commit()
    return {"status": "deleted", "concept_id": concept_id, "affected_emails": len(affected_email_ids)}


@router.post("/candidates/{candidate_id}/review", summary="Approve, merge, or reject a knowledge candidate")
def review_candidate(
    candidate_id: int,
    request: ReviewCandidateRequest,
    db: Session = Depends(get_db),
) -> dict[str, str | int | None]:
    candidate = db.get(KnowledgeCandidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Knowledge candidate not found")
    if candidate.status != "pending_review":
        raise HTTPException(status_code=409, detail="This candidate has already been reviewed")

    concept_id: int | None = None
    action = request.decision
    if request.decision == "reject":
        candidate.status = "rejected"
    elif request.decision == "merge":
        if candidate.proposed_match_id is None:
            raise HTTPException(status_code=409, detail="This candidate has no suggested concept to merge into")
        model = _concept_model(candidate.concept_type)
        concept = db.get(model, candidate.proposed_match_id) if model else None
        if concept is None:
            raise HTTPException(status_code=409, detail="The suggested concept no longer exists")
        if candidate.concept_type == "main_category" and concept.parent_id is not None:
            raise HTTPException(status_code=409, detail="The suggested concept is not a main category")
        alias = db.scalar(
            select(ConceptAlias.id).where(
                ConceptAlias.concept_type == candidate.concept_type,
                ConceptAlias.concept_id == concept.id,
                func.lower(ConceptAlias.alias) == candidate.candidate_name.casefold(),
            ).limit(1)
        )
        if alias is None:
            db.add(
                ConceptAlias(
                    concept_type=candidate.concept_type,
                    concept_id=concept.id,
                    alias=candidate.candidate_name,
                    confidence=1.0,
                    source="user",
                )
            )
        concept_id = concept.id
        candidate.status = "approved"
    else:
        model = _concept_model(candidate.concept_type)
        if model is None:
            raise HTTPException(status_code=422, detail="Unsupported knowledge concept type")
        name = (request.canonical_name or candidate.candidate_name).strip()
        normalized = normalize_concept(name)
        if candidate.concept_type == "main_category":
            existing = db.scalar(
                select(Category).where(Category.parent_id.is_(None), Category.normalized_name == normalized).limit(1)
            )
        elif model is Keyword:
            existing = db.scalar(select(Keyword).where(Keyword.normalized_keyword == normalized).limit(1))
        else:
            existing = db.scalar(select(model).where(model.normalized_name == normalized).limit(1))
        if existing is not None:
            raise HTTPException(status_code=409, detail="That concept already exists. Choose merge to add an alias.")

        if candidate.concept_type == "main_category":
            concept = Category(
                name=name,
                normalized_name=normalized,
                description=candidate.description,
                parent_id=None,
                category_type="main",
                status="active",
            )
        elif candidate.concept_type == "entity":
            concept = Entity(name=name, normalized_name=normalized, description=candidate.description)
        elif candidate.concept_type == "keyword":
            concept = Keyword(keyword=name, normalized_keyword=normalized, description=candidate.description)
        else:
            concept = DocumentType(name=name, normalized_name=normalized, description=candidate.description)
        db.add(concept)
        db.flush()
        concept_id = concept.id
        candidate.status = "approved"
        db.add(
            KnowledgeHistory(
                concept_type=candidate.concept_type,
                concept_id=concept.id,
                action="created_by_user_review",
                new_value=_concept_name(concept),
                reason=f"Approved from candidate {candidate.id}",
                source_email_id=candidate.source_email_id,
            )
        )

    if candidate.concept_type == "keyword" and concept_id is not None and candidate.source_email_id is not None:
        source_email = db.get(Email, candidate.source_email_id)
        keyword = db.get(Keyword, concept_id)
        if source_email is not None and keyword is not None and all(item.id != keyword.id for item in source_email.keywords):
            source_email.keywords.append(keyword)

    candidate.reviewed_at = datetime.now(UTC)
    db.commit()
    return {"status": candidate.status, "decision": action, "concept_id": concept_id}
