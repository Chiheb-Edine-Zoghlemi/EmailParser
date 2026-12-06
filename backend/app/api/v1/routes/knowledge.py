"""The Knowledge Center: each account's categories, keywords, document types, and entities.

Every request works on one account's knowledge (``account_id``; the account
chosen in the sidebar). Nothing here reads or changes another account's
concepts, aliases, or emails.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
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
    GmailAccount,
    KnowledgeCandidate,
    KnowledgeHistory,
    Keyword,
    RejectedLabel,
)
from app.schemas.ai import AssignLabelRequest, OrganizeRequest, ReviewCandidateRequest
from app.schemas.dashboard import (
    AssignLabelResponse,
    BulkConceptDelete,
    BulkLabelAction,
    BulkResult,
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
    reject_labels,
    rejected_keys,
    remove_concept,
    restore_labels,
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


def _account(db: Session, account_id: int | None) -> int | None:
    """The account whose knowledge a request uses.

    Defaults to the only account when there is just one, so older clients and
    single-mailbox setups keep working; with several accounts one must be chosen.
    """
    if account_id is not None:
        if db.get(GmailAccount, account_id) is None:
            raise HTTPException(status_code=404, detail="Account not found")
        return account_id
    ids = list(db.scalars(select(GmailAccount.id).limit(2)))
    if len(ids) == 1:
        return ids[0]
    if ids:
        raise HTTPException(status_code=422, detail="Choose an account in the sidebar first: each account has its own knowledge.")
    return None


def _get_concept(db: Session, label_type: str, concept_id: int, account_id: int | None):
    concept = db.get(MODELS[label_type], concept_id)
    if concept is None or (isinstance(concept, Category) and concept.parent_id is not None) or concept.account_id != account_id:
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


def _concept_count(db: Session, model, account_id: int | None) -> int:
    query = select(func.count(model.id)).where(model.account_id.is_(None) if account_id is None else model.account_id == account_id)
    if model is Category:
        query = query.where(Category.parent_id.is_(None))
    return _count(db, query)


@router.get("/summary", response_model=KnowledgeSummaryResponse, summary="Count one account's knowledge base")
def knowledge_summary(account_id: int | None = None, db: Session = Depends(get_db)) -> KnowledgeSummaryResponse:
    account = _account(db, account_id)
    return KnowledgeSummaryResponse(
        category_count=_concept_count(db, Category, account),
        entity_count=_concept_count(db, Entity, account),
        keyword_count=_concept_count(db, Keyword, account),
        document_type_count=_concept_count(db, DocumentType, account),
        unassigned_label_count=unassigned_label_count(db, account),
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
    summary="List one account's concepts, the raw labels grouped into each, and unassigned labels",
)
def knowledge_section(section: str, account_id: int | None = None, db: Session = Depends(get_db)) -> KnowledgeSectionResponse:
    label_type = _label_type(section)
    account = _account(db, account_id)
    mapping = build_mapping(db, label_type, account)
    stats = label_stats(db, label_type, account)
    rejected = rejected_keys(db, label_type, account)
    labels_by_concept: dict[int, list[KnowledgeLabelItem]] = {}
    emails_by_concept: dict[int, set[int]] = {}
    discoveries: list[KnowledgeLabelItem] = []
    dismissed: list[KnowledgeLabelItem] = []
    for stat in stats:
        concept = mapping.get(stat.key)
        if concept is None:
            item = KnowledgeLabelItem(name=stat.name, email_count=stat.email_count)
            (dismissed if stat.key in rejected else discoveries).append(item)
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
        for concept in list_concepts(db, label_type, account)
    ]
    concepts.sort(key=lambda item: (-item.email_count, item.name.casefold()))
    return KnowledgeSectionResponse(
        section=section,
        account_id=account,
        concepts=concepts,
        discoveries=discoveries,
        rejected=dismissed,
        label_count=len(stats),
        assigned_label_count=len(stats) - len(discoveries) - len(dismissed),
    )


@router.post(
    "/sections/{section}/organize",
    response_model=JobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Group one account's raw labels into a small list of concepts with Gemini",
)
def organize_section(
    section: str,
    request: OrganizeRequest = Body(default=OrganizeRequest()),
    account_id: int | None = None,
    db: Session = Depends(get_db),
) -> JobStartResponse:
    label_type = _label_type(section)
    account = _account(db, account_id)
    settings = get_settings()
    if not settings.gemini_api_key or not settings.gemini_model:
        raise HTTPException(status_code=409, detail="Configure GEMINI_API_KEY and GEMINI_MODEL in the backend environment first.")
    try:
        job = job_runner.start(
            f"knowledge_organize_{section}",
            lambda job_id: organize_labels(label_type, request.mode, account_id=account, job_id=job_id),
        )
    except JobAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobStartResponse(job_id=job.id)


def _assign(db: Session, label_type: str, account: int | None, label: str, concept) -> set[int]:
    """Point one raw label at a concept (or back to New discoveries). Returns affected emails."""
    key = normalize_concept(label)
    mapping = build_mapping(db, label_type, account)
    previous = mapping.get(key)
    if concept is None and mapping.sources.get(key) == "name":
        raise HTTPException(
            status_code=409,
            detail=f"“{label}” has the same name as a concept. Rename or remove that concept instead.",
        )
    assign_labels(db, label_type, {key: (label, concept)}, account_id=account, source="user")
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
    return emails_with_labels(db, label_type, [key], account)


@router.post(
    "/sections/{section}/labels",
    response_model=AssignLabelResponse,
    summary="Assign a raw label to a concept, to a new concept, or back to New discoveries",
)
def assign_label(section: str, request: AssignLabelRequest, account_id: int | None = None, db: Session = Depends(get_db)) -> AssignLabelResponse:
    label_type = _label_type(section)
    account = _account(db, account_id)
    label = " ".join(request.label.split())
    if not normalize_concept(label):
        raise HTTPException(status_code=422, detail="The label is empty")

    if request.new_concept_name:
        name = _clean_name(label_type, request.new_concept_name)
        concept = find_concept(db, label_type, name, account)
        if concept is None:
            concept = create_concept(db, label_type, name, account_id=account, user_defined=True)
            db.add(KnowledgeHistory(
                concept_type=label_type, concept_id=concept.id, action="created_by_user",
                new_value=concept_name(concept), reason=f"Created from the label “{label}”.",
            ))
    elif request.concept_id is not None:
        concept = _get_concept(db, label_type, request.concept_id, account)
    else:
        concept = None

    restore_labels(db, label_type, account, [label])
    affected = _assign(db, label_type, account, label, concept)
    apply_labels(db, (label_type,), affected)
    db.commit()
    return AssignLabelResponse(
        status="assigned" if concept else "unassigned",
        concept_id=concept.id if concept else None,
        affected_emails=len(affected),
    )


@router.post(
    "/sections/{section}/labels/bulk",
    response_model=BulkResult,
    summary="Confirm, reject, restore, or unassign many raw labels at once",
)
def bulk_labels(section: str, request: BulkLabelAction, account_id: int | None = None, db: Session = Depends(get_db)) -> BulkResult:
    """``confirm`` puts the labels into ``concept_id`` or makes each its own concept."""
    label_type = _label_type(section)
    account = _account(db, account_id)
    labels = list(dict.fromkeys(" ".join(label.split()) for label in request.labels if normalize_concept(label)))
    if not labels:
        raise HTTPException(status_code=422, detail="Choose at least one label")

    if request.action == "reject":
        changed = reject_labels(db, label_type, account, labels)
        db.commit()
        return BulkResult(status="rejected", changed=changed)
    if request.action == "restore":
        changed = restore_labels(db, label_type, account, labels)
        db.commit()
        return BulkResult(status="restored", changed=changed)

    affected: set[int] = set()
    target = _get_concept(db, label_type, request.concept_id, account) if request.concept_id is not None else None
    changed = 0
    restore_labels(db, label_type, account, labels)
    for label in labels:
        if request.action == "unassign":
            if build_mapping(db, label_type, account).sources.get(normalize_concept(label)) == "name":
                continue  # spelled like its concept; it can only leave by renaming the concept
            affected |= _assign(db, label_type, account, label, None)
        else:
            concept = target
            if concept is None:
                name = " ".join(label.split())[: NAME_LIMITS[label_type]]
                concept = find_concept(db, label_type, name, account)
                if concept is None:
                    concept = create_concept(db, label_type, name, account_id=account, user_defined=True)
                    db.add(KnowledgeHistory(
                        concept_type=label_type, concept_id=concept.id, action="created_by_user",
                        new_value=concept_name(concept), reason="Confirmed from New discoveries.",
                    ))
                else:
                    concept.user_defined = True
            affected |= _assign(db, label_type, account, label, concept)
        changed += 1
    apply_labels(db, (label_type,), affected)
    db.commit()
    return BulkResult(status="confirmed" if request.action == "confirm" else "unassigned", changed=changed, affected_emails=len(affected))


@router.post("/concepts/{section}", response_model=KnowledgeConceptResponse, status_code=201, summary="Add a knowledge concept")
def create_section_concept(
    section: str,
    request: KnowledgeConceptCreate,
    account_id: int | None = None,
    db: Session = Depends(get_db),
) -> KnowledgeConceptResponse:
    label_type = _label_type(section)
    account = _account(db, account_id)
    name = _clean_name(label_type, request.name)
    if find_concept(db, label_type, name, account) is not None:
        raise HTTPException(status_code=409, detail="That concept already exists")
    concept = create_concept(
        db, label_type, name, account_id=account, description=request.description, user_defined=True,
        entity_type=_entity_type(request.entity_type),
    )
    db.add(KnowledgeHistory(
        concept_type=label_type, concept_id=concept.id, action="created_by_user",
        new_value=name, reason="Added manually in the Knowledge center.",
    ))
    # Raw labels spelled like the new concept now belong to it.
    affected = emails_with_labels(db, label_type, [concept_key(concept)], account)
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
    account_id: int | None = None,
    db: Session = Depends(get_db),
) -> KnowledgeConceptResponse:
    label_type = _label_type(section)
    account = _account(db, account_id)
    concept = _get_concept(db, label_type, concept_id, account)
    old_name = concept_name(concept)
    new_name = _clean_name(label_type, request.name) if request.name is not None else old_name
    duplicate = find_concept(db, label_type, new_name, account)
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
            assign_labels(db, label_type, {old_key: (old_name, concept)}, account_id=account, source="user")
        db.add(KnowledgeHistory(
            concept_type=label_type, concept_id=concept.id, action="renamed_by_user",
            previous_value=old_name, new_value=new_name, reason="Edited in the Knowledge center.",
        ))
        affected |= emails_with_labels(db, label_type, [concept_key(concept)], account)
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


def _delete_concepts(db: Session, label_type: str, account: int | None, concept_ids: list[int]) -> set[int]:
    affected: set[int] = set()
    for concept_id in dict.fromkeys(concept_ids):
        concept = _get_concept(db, label_type, concept_id, account)
        affected |= remove_concept(
            db, label_type, concept,
            action="deleted_by_user",
            reason="Removed in the Knowledge center; its labels returned to New discoveries.",
        )
    apply_labels(db, (label_type,), affected)
    return affected


@router.delete("/concepts/{section}/{concept_id}", summary="Remove a concept; its labels return to New discoveries")
def delete_section_concept(section: str, concept_id: int, account_id: int | None = None, db: Session = Depends(get_db)) -> dict[str, int | str]:
    label_type = _label_type(section)
    account = _account(db, account_id)
    affected = _delete_concepts(db, label_type, account, [concept_id])
    db.commit()
    return {"status": "deleted", "concept_id": concept_id, "affected_emails": len(affected)}


@router.post("/concepts/{section}/bulk-delete", response_model=BulkResult, summary="Remove several concepts at once")
def bulk_delete_concepts(section: str, request: BulkConceptDelete, account_id: int | None = None, db: Session = Depends(get_db)) -> BulkResult:
    label_type = _label_type(section)
    account = _account(db, account_id)
    affected = _delete_concepts(db, label_type, account, request.concept_ids)
    db.commit()
    return BulkResult(status="deleted", changed=len(set(request.concept_ids)), affected_emails=len(affected))


@router.get("/candidates", response_model=list[KnowledgeCandidateResponse], summary="List knowledge review candidates")
def list_candidates(
    status_filter: str = "pending_review",
    concept_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=250),
    db: Session = Depends(get_db),
) -> list[KnowledgeCandidateResponse]:
    query = select(KnowledgeCandidate).order_by(KnowledgeCandidate.created_at.desc()).limit(limit)
    if status_filter != "all":
        query = query.where(KnowledgeCandidate.status == status_filter)
    if concept_type:
        query = query.where(KnowledgeCandidate.concept_type == concept_type)
    candidates = db.scalars(query).all()
    return [KnowledgeCandidateResponse.model_validate(candidate) for candidate in candidates]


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
    model = MODELS.get(candidate.concept_type)
    if model is None:
        raise HTTPException(status_code=422, detail="Unsupported knowledge concept type")
    # A candidate belongs to the account of the email it came from.
    source = db.get(Email, candidate.source_email_id) if candidate.source_email_id else None
    account = source.account_id if source is not None else None

    concept_id: int | None = None
    if request.decision == "reject":
        candidate.status = "rejected"
    elif request.decision == "merge":
        if candidate.proposed_match_id is None:
            raise HTTPException(status_code=409, detail="This candidate has no suggested concept to merge into")
        concept = db.get(model, candidate.proposed_match_id)
        if concept is None or concept.account_id != account:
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
                concept_type=candidate.concept_type, concept_id=concept.id, account_id=account,
                alias=candidate.candidate_name, confidence=1.0, source="user",
            ))
        concept_id = concept.id
        candidate.status = "approved"
        if candidate.concept_type == "entity" and source is not None:
            _link_entity(source, concept)
    else:
        name = (request.canonical_name or candidate.candidate_name).strip()
        if find_concept(db, candidate.concept_type, name, account) is not None:
            raise HTTPException(status_code=409, detail="That concept already exists. Choose merge to add an alias.")
        concept = create_concept(
            db, candidate.concept_type, name, account_id=account, description=candidate.description, user_defined=True,
        )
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
        if candidate.concept_type == "entity" and source is not None:
            _link_entity(source, concept)

    candidate.reviewed_at = datetime.now(UTC)
    db.commit()
    return {"status": candidate.status, "decision": request.decision, "concept_id": concept_id}


def _link_entity(email: Email, entity: Entity) -> None:
    if all(item.id != entity.id for item in email.entities):
        email.entities.append(entity)


# Re-exported for tests that build rows directly.
__all__ = ["router", "RejectedLabel"]
