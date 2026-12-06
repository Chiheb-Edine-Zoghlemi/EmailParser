from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models import (
    Category,
    ConceptAlias,
    DocumentType,
    Email,
    Entity,
    KnowledgeCandidate,
    KnowledgeHistory,
    Keyword,
)
from app.schemas.ai import AssignLabelRequest, OrganizeRequest, ReviewCandidateRequest
from app.schemas.dashboard import (
    AssignLabelResponse,
    JobStartResponse,
    KnowledgeCandidateResponse,
    KnowledgeConceptCreate,
    KnowledgeConceptDetail,
    KnowledgeConceptResponse,
    KnowledgeConceptUpdate,
    KnowledgeLabelItem,
    KnowledgeSectionResponse,
    KnowledgeSummaryResponse,
)
from app.services.jobs import JobAlreadyRunning, job_runner
from app.services.knowledge.labels import (
    ENTITY_TYPES,
    MODELS,
    NAME_LIMITS,
    SECTION_LABEL_TYPES,
    apply_labels,
    assign_labels,
    build_mapping,
    concept_email_ids,
    concept_key,
    concept_name,
    create_concept,
    emails_with_labels,
    find_concept,
    label_stats,
    list_concepts,
    remove_concept,
    unassigned_label_count,
)
from app.services.knowledge.organizer import organize_labels
from app.services.knowledge.resolver import normalize_concept

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _count(db: Session, statement) -> int:
    return int(db.scalar(statement) or 0)


def _label_type(section: str) -> str:
    label_type = SECTION_LABEL_TYPES.get(section)
    if label_type is None:
        raise HTTPException(status_code=404, detail="Unknown knowledge section")
    return label_type


def _get_concept(db: Session, label_type: str, concept_id: int):
    concept = db.get(MODELS[label_type], concept_id)
    if concept is None or (isinstance(concept, Category) and concept.parent_id is not None):
        raise HTTPException(status_code=404, detail="Knowledge concept not found")
    return concept


def _entity_type(value: str | None) -> str:
    if value is None:
        return "other"
    if value not in ENTITY_TYPES:
        raise HTTPException(status_code=422, detail=f"Entity type must be one of: {', '.join(ENTITY_TYPES)}")
    return value


def _clean_name(label_type: str, value: str) -> str:
    name = " ".join(value.split())
    if not normalize_concept(name):
        raise HTTPException(status_code=422, detail="Enter a name containing letters or numbers")
    limit = NAME_LIMITS[label_type]
    if len(name) > limit:
        raise HTTPException(status_code=422, detail=f"Names in this group can be at most {limit} characters")
    return name


@router.get("/summary", response_model=KnowledgeSummaryResponse, summary="Count the local knowledge base")
def knowledge_summary(db: Session = Depends(get_db)) -> KnowledgeSummaryResponse:
    return KnowledgeSummaryResponse(
        category_count=_count(db, select(func.count(Category.id)).where(Category.parent_id.is_(None))),
        entity_count=_count(db, select(func.count(Entity.id))),
        keyword_count=_count(db, select(func.count(Keyword.id))),
        document_type_count=_count(db, select(func.count(DocumentType.id))),
        unassigned_label_count=unassigned_label_count(db),
        pending_entity_review_count=_count(
            db,
            select(func.count(KnowledgeCandidate.id)).where(
                KnowledgeCandidate.status == "pending_review", KnowledgeCandidate.concept_type == "entity"
            ),
        ),
    )


@router.get(
    "/sections/{section}",
    response_model=KnowledgeSectionResponse,
    summary="List one section's concepts, the raw labels grouped into each, and unassigned labels",
)
def knowledge_section(section: str, account_id: int | None = None, db: Session = Depends(get_db)) -> KnowledgeSectionResponse:
    label_type = _label_type(section)
    mapping = build_mapping(db, label_type)
    # With an account, counts and discoveries come from that mailbox only.
    stats = label_stats(db, label_type, account_id)
    labels_by_concept: dict[int, list[KnowledgeLabelItem]] = {}
    emails_by_concept: dict[int, set[int]] = {}
    discoveries: list[KnowledgeLabelItem] = []
    for stat in stats:
        concept = mapping.get(stat.key)
        if concept is None:
            discoveries.append(KnowledgeLabelItem(name=stat.name, email_count=stat.email_count))
            continue
        labels_by_concept.setdefault(concept.id, []).append(
            KnowledgeLabelItem(name=stat.name, email_count=stat.email_count, assigned_by=mapping.sources[stat.key])
        )
        emails_by_concept.setdefault(concept.id, set()).update(stat.email_ids)

    concepts = [
        KnowledgeConceptDetail(
            id=concept.id,
            name=concept_name(concept),
            description=concept.description,
            email_count=len(emails_by_concept.get(concept.id, ())),
            user_defined=concept.user_defined,
            entity_type=getattr(concept, "entity_type", None),
            protected=getattr(concept, "protected", None),
            labels=labels_by_concept.get(concept.id, []),
        )
        for concept in list_concepts(db, label_type)
    ]
    concepts.sort(key=lambda item: (-item.email_count, item.name.casefold()))
    return KnowledgeSectionResponse(
        section=section,
        concepts=concepts,
        discoveries=discoveries,
        label_count=len(stats),
        assigned_label_count=len(stats) - len(discoveries),
    )


@router.post(
    "/sections/{section}/organize",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Group a section's raw labels into a small list of concepts with Gemini",
)
def organize_section(section: str, request: OrganizeRequest = Body(default=OrganizeRequest())) -> JobStartResponse:
    label_type = _label_type(section)
    settings = get_settings()
    if not settings.gemini_api_key or not settings.gemini_model:
        raise HTTPException(status_code=409, detail="Configure GEMINI_API_KEY and GEMINI_MODEL in the backend environment first.")
    try:
        job = job_runner.start(
            f"knowledge_organize_{section}",
            lambda job_id: organize_labels(label_type, request.mode, job_id=job_id),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)


@router.post(
    "/sections/{section}/labels",
    response_model=AssignLabelResponse,
    summary="Assign a raw label to a concept, to a new concept, or back to New discoveries",
)
def assign_label(section: str, request: AssignLabelRequest, db: Session = Depends(get_db)) -> AssignLabelResponse:
    label_type = _label_type(section)
    label = " ".join(request.label.split())
    key = normalize_concept(label)
    if not key:
        raise HTTPException(status_code=422, detail="The label is empty")

    if request.new_concept_name:
        name = _clean_name(label_type, request.new_concept_name)
        concept = find_concept(db, label_type, name)
        if concept is None:
            concept = create_concept(db, label_type, name, user_defined=True)
            db.add(KnowledgeHistory(
                concept_type=label_type, concept_id=concept.id, action="created_by_user",
                new_value=concept_name(concept), reason=f"Created from the label “{label}”.",
            ))
    elif request.concept_id is not None:
        concept = _get_concept(db, label_type, request.concept_id)
    else:
        concept = None

    mapping = build_mapping(db, label_type)
    previous = mapping.get(key)
    if concept is None and mapping.sources.get(key) == "name":
        raise HTTPException(
            status_code=409,
            detail="This label has the same name as a concept. Rename or remove that concept instead.",
        )
    assign_labels(db, label_type, {key: (label, concept)}, source="user")
    history_concept = concept or previous
    if history_concept is not None:
        db.add(KnowledgeHistory(
            concept_type=label_type,
            concept_id=history_concept.id,
            action="label_assigned_by_user" if concept else "label_unassigned_by_user",
            previous_value=concept_name(previous) if previous else None,
            new_value=label,
            reason="Changed in the Knowledge center.",
        ))
    affected = emails_with_labels(db, label_type, [key])
    apply_labels(db, (label_type,), affected)
    db.commit()
    return AssignLabelResponse(
        status="assigned" if concept else "unassigned",
        concept_id=concept.id if concept else None,
        affected_emails=len(affected),
    )


@router.post("/concepts/{section}", response_model=KnowledgeConceptResponse, status_code=201, summary="Add a knowledge concept")
def create_section_concept(
    section: str,
    request: KnowledgeConceptCreate,
    db: Session = Depends(get_db),
) -> KnowledgeConceptResponse:
    label_type = _label_type(section)
    name = _clean_name(label_type, request.name)
    if find_concept(db, label_type, name) is not None:
        raise HTTPException(status_code=409, detail="That concept already exists")
    concept = create_concept(
        db, label_type, name, description=request.description, user_defined=True,
        entity_type=_entity_type(request.entity_type),
    )
    db.add(KnowledgeHistory(
        concept_type=label_type, concept_id=concept.id, action="created_by_user",
        new_value=name, reason="Added manually in the Knowledge center.",
    ))
    # Raw labels spelled like the new concept now belong to it.
    affected = emails_with_labels(db, label_type, [concept_key(concept)])
    apply_labels(db, (label_type,), affected)
    db.commit()
    return KnowledgeConceptResponse(
        id=concept.id, name=name, description=concept.description, email_count=len(affected), user_defined=True,
        entity_type=getattr(concept, "entity_type", None),
    )


@router.patch("/concepts/{section}/{concept_id}", response_model=KnowledgeConceptResponse, summary="Rename or describe a knowledge concept")
def update_section_concept(
    section: str,
    concept_id: int,
    request: KnowledgeConceptUpdate,
    db: Session = Depends(get_db),
) -> KnowledgeConceptResponse:
    label_type = _label_type(section)
    concept = _get_concept(db, label_type, concept_id)
    old_name = concept_name(concept)
    new_name = _clean_name(label_type, request.name) if request.name is not None else old_name
    duplicate = find_concept(db, label_type, new_name)
    if duplicate is not None and duplicate.id != concept.id:
        raise HTTPException(status_code=409, detail="Another concept already uses that name")

    if new_name != old_name:
        affected = concept_email_ids(db, label_type, concept)
        old_key = concept_key(concept)
        if isinstance(concept, Keyword):
            concept.keyword, concept.normalized_keyword = new_name, normalize_concept(new_name)
        else:
            concept.name, concept.normalized_name = new_name, normalize_concept(new_name)
        db.flush()
        if normalize_concept(new_name) != old_key:
            # Labels spelled like the old name keep pointing at this concept.
            assign_labels(db, label_type, {old_key: (old_name, concept)}, source="user")
        db.add(KnowledgeHistory(
            concept_type=label_type, concept_id=concept.id, action="renamed_by_user",
            previous_value=old_name, new_value=new_name, reason="Edited in the Knowledge center.",
        ))
        affected |= emails_with_labels(db, label_type, [concept_key(concept)])
        apply_labels(db, (label_type,), affected)
    if "description" in request.model_fields_set:
        concept.description = request.description
    if request.entity_type is not None and label_type == "entity":
        concept.entity_type = _entity_type(request.entity_type)
    if request.protected is not None and label_type == "main_category":
        concept.protected = request.protected
    concept.user_defined = True
    db.commit()
    return KnowledgeConceptResponse(
        id=concept.id,
        name=concept_name(concept),
        description=concept.description,
        email_count=len(concept_email_ids(db, label_type, concept)),
        user_defined=True,
        entity_type=getattr(concept, "entity_type", None),
        protected=getattr(concept, "protected", None),
    )


@router.delete("/concepts/{section}/{concept_id}", summary="Remove a concept; its labels return to New discoveries")
def delete_section_concept(section: str, concept_id: int, db: Session = Depends(get_db)) -> dict[str, int | str]:
    label_type = _label_type(section)
    concept = _get_concept(db, label_type, concept_id)
    affected = remove_concept(
        db, label_type, concept,
        action="deleted_by_user",
        reason="Removed in the Knowledge center; its labels returned to New discoveries.",
    )
    apply_labels(db, (label_type,), affected)
    db.commit()
    return {"status": "deleted", "concept_id": concept_id, "affected_emails": len(affected)}


@router.get("/candidates", response_model=list[KnowledgeCandidateResponse], summary="List knowledge review candidates")
def list_candidates(
    status_filter: str = "pending_review",
    concept_type: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[KnowledgeCandidateResponse]:
    limit = min(max(limit, 1), 250)
    query = select(KnowledgeCandidate).order_by(KnowledgeCandidate.created_at.desc()).limit(limit)
    if status_filter != "all":
        query = query.where(KnowledgeCandidate.status == status_filter)
    if concept_type:
        query = query.where(KnowledgeCandidate.concept_type == concept_type)
    candidates = db.scalars(query).all()
    return [KnowledgeCandidateResponse.model_validate(candidate) for candidate in candidates]


def _candidate_model(concept_type: str):
    return {"main_category": Category, "entity": Entity, "keyword": Keyword, "document_type": DocumentType}.get(concept_type)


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
    model = _candidate_model(candidate.concept_type)
    if model is None:
        raise HTTPException(status_code=422, detail="Unsupported knowledge concept type")
    if request.decision == "reject":
        candidate.status = "rejected"
    elif request.decision == "merge":
        if candidate.proposed_match_id is None:
            raise HTTPException(status_code=409, detail="This candidate has no suggested concept to merge into")
        concept = db.get(model, candidate.proposed_match_id)
        if concept is None:
            raise HTTPException(status_code=409, detail="The suggested concept no longer exists")
        alias = db.scalar(
            select(ConceptAlias.id).where(
                ConceptAlias.concept_type == candidate.concept_type,
                ConceptAlias.concept_id == concept.id,
                func.lower(ConceptAlias.alias) == candidate.candidate_name.casefold(),
            ).limit(1)
        )
        if alias is None:
            db.add(ConceptAlias(
                concept_type=candidate.concept_type, concept_id=concept.id,
                alias=candidate.candidate_name, confidence=1.0, source="user",
            ))
        concept_id = concept.id
        candidate.status = "approved"
        if candidate.concept_type == "entity" and candidate.source_email_id is not None:
            _link_entity(db, candidate.source_email_id, concept)
    else:
        name = (request.canonical_name or candidate.candidate_name).strip()
        normalized = normalize_concept(name)
        column = model.normalized_keyword if model is Keyword else model.normalized_name
        if db.scalar(select(model.id).where(column == normalized).limit(1)) is not None:
            raise HTTPException(status_code=409, detail="That concept already exists. Choose merge to add an alias.")
        if model is Entity:
            concept = Entity(name=name, normalized_name=normalized, description=candidate.description)
        else:
            concept = create_concept(db, candidate.concept_type, name, description=candidate.description, user_defined=True)
        db.add(concept)
        db.flush()
        concept_id = concept.id
        candidate.status = "approved"
        db.add(KnowledgeHistory(
            concept_type=candidate.concept_type,
            concept_id=concept.id,
            action="created_by_user_review",
            new_value=concept_name(concept),
            reason=f"Approved from candidate {candidate.id}",
            source_email_id=candidate.source_email_id,
        ))
        if candidate.concept_type == "entity" and candidate.source_email_id is not None:
            _link_entity(db, candidate.source_email_id, concept)

    candidate.reviewed_at = datetime.now(UTC)
    db.commit()
    return {"status": candidate.status, "decision": request.decision, "concept_id": concept_id}


def _link_entity(db: Session, email_id: int, entity: Entity) -> None:
    email = db.get(Email, email_id)
    if email is not None and all(item.id != entity.id for item in email.entities):
        email.entities.append(entity)
