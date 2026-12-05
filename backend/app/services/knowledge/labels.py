"""Map raw AI labels onto Knowledge Center concepts and apply them to emails.

Analysis stores each email's category, document type, and keywords exactly as
the AI extracted them (``ExtractedLabel``). A raw label belongs to a concept when:

1. the user assigned it to that concept (alias with source "user"), or
2. its normalized text equals the concept's name, or
3. AI organization assigned it to that concept (any other alias).

Labels that match none of these are "new discoveries". After any change to the
mapping, ``apply_labels`` rewrites the affected emails: category and keyword
links, plus the category and document type names on the latest analysis.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Category,
    Classification,
    ConceptAlias,
    DocumentType,
    Email,
    Entity,
    ExtractedLabel,
    Keyword,
    KnowledgeCandidate,
    KnowledgeHistory,
    KnowledgeRelationship,
)
from app.models.models import email_entities
from app.services.knowledge.resolver import normalize_concept

LABEL_TYPES = ("main_category", "keyword", "document_type", "entity")
SECTION_LABEL_TYPES = {"categories": "main_category", "keywords": "keyword", "documents": "document_type", "entities": "entity"}
MODELS = {"main_category": Category, "keyword": Keyword, "document_type": DocumentType, "entity": Entity}
NAME_LIMITS = {"main_category": 100, "keyword": 100, "document_type": 120, "entity": 200}
ENTITY_TYPES = ("company", "brand", "government", "person", "organization", "service", "other")
MAX_ENTITIES_PER_EMAIL = 8
USER_CORRECTION_MODEL = "user-correction"
MAX_KEYWORDS_PER_EMAIL = 12


def concept_name(concept: Any) -> str:
    return concept.keyword if isinstance(concept, Keyword) else concept.name


def concept_key(concept: Any) -> str:
    return concept.normalized_keyword if isinstance(concept, Keyword) else concept.normalized_name


def list_concepts(db: Session, label_type: str) -> list[Any]:
    model = MODELS[label_type]
    query = select(model)
    if model is Category:
        query = query.where(Category.parent_id.is_(None))
    return list(db.scalars(query.order_by(model.id)).all())


def find_concept(db: Session, label_type: str, name: str) -> Any | None:
    model = MODELS[label_type]
    key = normalize_concept(name)
    column = model.normalized_keyword if model is Keyword else model.normalized_name
    query = select(model).where(column == key)
    if model is Category:
        query = query.where(Category.parent_id.is_(None))
    return db.scalar(query.limit(1))


def create_concept(
    db: Session,
    label_type: str,
    name: str,
    *,
    description: str | None = None,
    user_defined: bool = False,
    entity_type: str | None = None,
) -> Any:
    name = " ".join(name.split())[: NAME_LIMITS[label_type]]
    key = normalize_concept(name)
    if label_type == "main_category":
        concept = Category(
            name=name, normalized_name=key, description=description,
            category_type="main", status="active", user_defined=user_defined,
        )
    elif label_type == "keyword":
        concept = Keyword(keyword=name, normalized_keyword=key, description=description, user_defined=user_defined)
    elif label_type == "entity":
        concept = Entity(
            name=name, normalized_name=key, description=description, user_defined=user_defined,
            entity_type=entity_type if entity_type in ENTITY_TYPES else "other",
        )
    else:
        concept = DocumentType(name=name, normalized_name=key, description=description, user_defined=user_defined)
    db.add(concept)
    db.flush()
    return concept


def record_labels(
    db: Session,
    email: Email,
    *,
    category: str | None,
    document_type: str | None,
    keywords: Iterable[str],
    entities: Iterable[tuple[str, str | None, bool]] = (),
) -> None:
    """Replace an email's raw labels with those from its newest analysis.

    ``entities`` holds (name, entity type, sent this email) tuples.
    """
    email.extracted_labels.clear()
    db.flush()
    seen: set[tuple[str, str]] = set()
    values: list[tuple[str, str]] = []
    if category:
        values.append(("main_category", category))
    if document_type:
        values.append(("document_type", document_type))
    keyword_count = 0
    for keyword in keywords:
        if keyword_count == MAX_KEYWORDS_PER_EMAIL:
            break
        values.append(("keyword", keyword))
        keyword_count += 1
    for label_type, raw in values:
        name = " ".join(str(raw).split())[:220]
        key = normalize_concept(name)[:240]
        if not key or (label_type, key) in seen:
            continue
        seen.add((label_type, key))
        email.extracted_labels.append(ExtractedLabel(label_type=label_type, name=name, normalized_name=key))
    by_key: dict[str, ExtractedLabel] = {}
    for raw_name, entity_type, is_sender in list(entities)[:MAX_ENTITIES_PER_EMAIL]:
        name = " ".join(str(raw_name).split())[:220]
        key = normalize_concept(name)[:240]
        if not key:
            continue
        if key in by_key:
            by_key[key].is_sender = by_key[key].is_sender or bool(is_sender)
            continue
        label = ExtractedLabel(
            label_type="entity", name=name, normalized_name=key,
            entity_type=entity_type if entity_type in ENTITY_TYPES else "other", is_sender=bool(is_sender),
        )
        by_key[key] = label
        email.extracted_labels.append(label)


@dataclass
class LabelMapping:
    """Which concept each normalized raw label belongs to, and why."""

    concepts: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)  # "user", "name", or "ai"

    def get(self, key: str) -> Any | None:
        return self.concepts.get(key)


def build_mapping(db: Session, label_type: str) -> LabelMapping:
    concepts = list_concepts(db, label_type)
    by_id = {concept.id: concept for concept in concepts}
    mapping = LabelMapping()
    user_aliases: dict[str, Any] = {}
    for alias in db.scalars(select(ConceptAlias).where(ConceptAlias.concept_type == label_type).order_by(ConceptAlias.id)):
        concept = by_id.get(alias.concept_id)
        key = normalize_concept(alias.alias)
        if concept is None or not key:
            continue
        if alias.source == "user":
            user_aliases[key] = concept
        else:
            mapping.concepts[key] = concept
            mapping.sources[key] = "ai"
    for concept in concepts:
        mapping.concepts[concept_key(concept)] = concept
        mapping.sources[concept_key(concept)] = "name"
    for key, concept in user_aliases.items():
        mapping.concepts[key] = concept
        mapping.sources[key] = "user"
    return mapping


def assign_labels(
    db: Session,
    label_type: str,
    assignments: dict[str, tuple[str, Any | None]],
    *,
    source: str,
) -> None:
    """Point raw labels at concepts. ``assignments`` maps key -> (display name, concept or None)."""
    if not assignments:
        return
    existing = db.scalars(select(ConceptAlias).where(ConceptAlias.concept_type == label_type)).all()
    for alias in existing:
        if normalize_concept(alias.alias) in assignments:
            db.delete(alias)
    # Deletes must reach the database before inserts that may reuse the same
    # alias text; the unit of work would otherwise insert first.
    db.flush()
    for key, (name, concept) in assignments.items():
        if concept is None or concept_key(concept) == key:
            continue  # unassigned, or already matched by the concept's own name
        db.add(ConceptAlias(concept_type=label_type, concept_id=concept.id, alias=name[:220], confidence=1.0, source=source))
    db.flush()


def emails_with_labels(db: Session, label_type: str, keys: Iterable[str]) -> set[int]:
    keys = list(set(keys))
    found: set[int] = set()
    for offset in range(0, len(keys), 500):
        found.update(db.scalars(
            select(ExtractedLabel.email_id).where(
                ExtractedLabel.label_type == label_type,
                ExtractedLabel.normalized_name.in_(keys[offset:offset + 500]),
            )
        ).all())
    return found


def concept_email_ids(db: Session, label_type: str, concept: Any, mapping: LabelMapping | None = None) -> set[int]:
    mapping = mapping or build_mapping(db, label_type)
    keys = [key for key, mapped in mapping.concepts.items() if mapped.id == concept.id]
    ids = emails_with_labels(db, label_type, keys)
    if isinstance(concept, (Category, Keyword, Entity)):
        ids.update(email.id for email in concept.emails)
    return ids


def apply_labels(
    db: Session,
    label_types: Iterable[str] = LABEL_TYPES,
    email_ids: Iterable[int] | None = None,
) -> int:
    """Rewrite emails from their raw labels and the current mapping."""
    label_types = tuple(label_types)
    mappings = {label_type: build_mapping(db, label_type) for label_type in label_types}
    if email_ids is None:
        ids = list(db.scalars(
            select(ExtractedLabel.email_id).where(ExtractedLabel.label_type.in_(label_types)).distinct()
        ).all())
    else:
        ids = list(set(email_ids))

    for offset in range(0, len(ids), 400):
        chunk = ids[offset:offset + 400]
        emails = db.scalars(
            select(Email)
            .where(Email.id.in_(chunk))
            .options(
                selectinload(Email.extracted_labels), selectinload(Email.categories),
                selectinload(Email.keywords), selectinload(Email.entities),
            )
        ).all()
        latest_ids = (
            select(func.max(Classification.id))
            .where(Classification.email_id.in_(chunk))
            .group_by(Classification.email_id)
        )
        latest = {item.email_id: item for item in db.scalars(select(Classification).where(Classification.id.in_(latest_ids)))}
        senders: list[tuple[int, int]] = []
        for email in emails:
            classification = latest.get(email.id)
            if classification is not None and classification.ai_model == USER_CORRECTION_MODEL:
                continue  # the user's own correction wins over raw AI labels
            labels: dict[str, list[ExtractedLabel]] = defaultdict(list)
            for label in email.extracted_labels:
                labels[label.label_type].append(label)

            if "main_category" in label_types and labels["main_category"]:
                raw = labels["main_category"][0]
                concept = mappings["main_category"].get(raw.normalized_name)
                email.categories = [concept] if concept else []
                if classification is not None:
                    classification.main_category = (concept_name(concept) if concept else raw.name)[:80]
            if "document_type" in label_types and labels["document_type"] and classification is not None:
                raw = labels["document_type"][0]
                concept = mappings["document_type"].get(raw.normalized_name)
                classification.document_type = (concept_name(concept) if concept else raw.name)[:100]
            if "keyword" in label_types:
                keywords: list[Keyword] = []
                for label in labels["keyword"]:
                    concept = mappings["keyword"].get(label.normalized_name)
                    if concept is not None and concept not in keywords:
                        keywords.append(concept)
                email.keywords = keywords
            if "entity" in label_types:
                entities: list[Entity] = []
                for label in labels["entity"]:
                    concept = mappings["entity"].get(label.normalized_name)
                    if concept is None:
                        continue
                    if concept not in entities:
                        entities.append(concept)
                    if label.is_sender:
                        senders.append((email.id, concept.id))
                email.entities = entities
        db.flush()
        # Mark which linked entities sent each email (the rest are mentioned).
        for email_id, entity_id in set(senders):
            db.execute(
                update(email_entities)
                .where(email_entities.c.email_id == email_id, email_entities.c.entity_id == entity_id)
                .values(is_primary=True)
            )
    return len(ids)


def remove_concept(db: Session, label_type: str, concept: Any, *, action: str, reason: str) -> set[int]:
    """Delete a concept and everything pointing at it. Returns the affected email ids.

    The caller runs ``apply_labels`` for those emails afterwards; their raw
    labels become new discoveries unless another concept matches them.
    """
    affected = concept_email_ids(db, label_type, concept)
    name = concept_name(concept)
    if isinstance(concept, (Category, Keyword, Entity)):
        concept.emails.clear()
    db.execute(delete(ConceptAlias).where(ConceptAlias.concept_type == label_type, ConceptAlias.concept_id == concept.id))
    db.execute(
        delete(KnowledgeRelationship).where(
            ((KnowledgeRelationship.source_concept_type == label_type) & (KnowledgeRelationship.source_concept_id == concept.id))
            | ((KnowledgeRelationship.target_concept_type == label_type) & (KnowledgeRelationship.target_concept_id == concept.id))
        )
    )
    for candidate in db.scalars(
        select(KnowledgeCandidate).where(
            KnowledgeCandidate.concept_type == label_type,
            KnowledgeCandidate.proposed_match_id == concept.id,
        )
    ):
        candidate.proposed_match_id = None
    db.add(KnowledgeHistory(concept_type=label_type, concept_id=concept.id, action=action, previous_value=name, reason=reason))
    db.delete(concept)
    db.flush()
    return affected


def unassigned_label_count(db: Session) -> int:
    """Distinct raw labels that no concept claims yet (the "new discoveries")."""
    total = 0
    for label_type in LABEL_TYPES:
        mapping = build_mapping(db, label_type)
        keys = db.scalars(
            select(ExtractedLabel.normalized_name).where(ExtractedLabel.label_type == label_type).distinct()
        ).all()
        total += sum(1 for key in keys if key not in mapping.concepts)
    return total


@dataclass
class LabelStat:
    key: str
    name: str
    email_ids: set[int]

    @property
    def email_count(self) -> int:
        return len(self.email_ids)


def label_stats(db: Session, label_type: str, account_id: int | None = None) -> list[LabelStat]:
    """Distinct raw labels of one type, most used first (optionally from one mailbox)."""
    names: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    emails: dict[str, set[int]] = defaultdict(set)
    query = select(ExtractedLabel.normalized_name, ExtractedLabel.name, ExtractedLabel.email_id).where(
        ExtractedLabel.label_type == label_type
    )
    if account_id is not None:
        query = query.join(Email, Email.id == ExtractedLabel.email_id).where(Email.account_id == account_id)
    for key, name, email_id in db.execute(query):
        names[key][name] += 1
        emails[key].add(email_id)
    stats = [
        LabelStat(key=key, name=max(variants.items(), key=lambda item: (item[1], item[0]))[0], email_ids=emails[key])
        for key, variants in names.items()
    ]
    return sorted(stats, key=lambda stat: (-stat.email_count, stat.name.casefold()))
