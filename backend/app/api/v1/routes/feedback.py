from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Category, Classification, DocumentType, Email, Entity, ExtractedLabel, KnowledgeFeedback, KnowledgeHistory, Keyword
from app.schemas.ai import EmailCorrection
from app.schemas.dashboard import FeedbackResponse
from app.services.knowledge.labels import apply_labels
from app.services.knowledge.resolver import normalize_concept

router = APIRouter(prefix="/emails", tags=["email feedback"])


def _category(db: Session, name: str) -> Category:
    normalized = normalize_concept(name)
    category = db.scalar(
        select(Category).where(Category.normalized_name == normalized, Category.parent_id.is_(None)).limit(1)
    )
    if category is None:
        category = Category(
            name=name,
            normalized_name=normalized,
            description="Created from an explicit user correction.",
            parent_id=None,
            category_type="main",
            status="active",
        )
        db.add(category)
        db.flush()
        db.add(
            KnowledgeHistory(
                concept_type="main_category",
                concept_id=category.id,
                action="created_from_user_correction",
                new_value=name,
                reason="User corrected an email classification.",
            )
        )
    return category


def _bool_value(value: str) -> bool:
    normalized = value.strip().casefold()
    if normalized in {"true", "yes", "1"}:
        return True
    if normalized in {"false", "no", "0"}:
        return False
    raise HTTPException(status_code=422, detail="Boolean corrections must be true or false")


@router.post("/{email_id}/feedback", response_model=FeedbackResponse, status_code=201, summary="Record a user correction")
def correct_email(
    email_id: int,
    correction: EmailCorrection,
    db: Session = Depends(get_db),
) -> FeedbackResponse:
    email = db.get(Email, email_id)
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")

    latest = email.classifications[0] if email.classifications else None
    previous = correction.previous_value
    correction_type = correction.correction_type
    value = correction.corrected_value.strip()

    if correction_type == "entity":
        if previous:
            old = normalize_concept(previous)
            email.entities = [item for item in email.entities if normalize_concept(item.name) != old]
        normalized = normalize_concept(value)
        entity = db.scalar(select(Entity).where(Entity.normalized_name == normalized).limit(1))
        if entity is None:
            entity = Entity(name=value, normalized_name=normalized, entity_type="company")
            db.add(entity)
            db.flush()
            db.add(KnowledgeHistory(concept_type="entity", concept_id=entity.id, action="created_from_user_correction", new_value=value, source_email_id=email.id))
        if entity not in email.entities:
            email.entities.append(entity)
    elif correction_type == "keyword":
        # Keywords come from the email's raw labels, so correct those; links
        # are then rebuilt from them and survive later AI organization.
        normalized = normalize_concept(value)
        if not normalized:
            raise HTTPException(status_code=422, detail="Enter a keyword containing letters or numbers")
        old = normalize_concept(previous) if previous else None
        for label in list(email.extracted_labels):
            if label.label_type == "keyword" and label.normalized_name in {old, normalized}:
                email.extracted_labels.remove(label)
        db.flush()
        email.extracted_labels.append(ExtractedLabel(label_type="keyword", name=value[:220], normalized_name=normalized[:240]))
        keyword = db.scalar(select(Keyword).where(Keyword.normalized_keyword == normalized).limit(1))
        if keyword is None:
            keyword = Keyword(keyword=value, normalized_keyword=normalized, user_defined=True)
            db.add(keyword)
            db.flush()
            db.add(KnowledgeHistory(concept_type="keyword", concept_id=keyword.id, action="created_from_user_correction", new_value=value, source_email_id=email.id))
        db.flush()
        apply_labels(db, ("keyword",), [email.id])
    else:
        if latest:
            updated = Classification(
                email=email,
                main_category=latest.main_category,
                document_type=latest.document_type,
                importance_score=latest.importance_score,
                urgency_score=latest.urgency_score,
                confidence=1.0,
                requires_action=latest.requires_action,
                requires_reply=latest.requires_reply,
                deadline=latest.deadline,
                summary=latest.summary,
                reasoning=f"Updated by user correction: {correction.feedback or value}",
                recommendation=latest.recommendation,
                ai_model="user-correction",
                prompt_version="feedback-v1",
                extracted_data=latest.extracted_data,
            )
        else:
            updated = Classification(
                email=email,
                main_category="OTHER",
                importance_score=0,
                urgency_score=0,
                confidence=1.0,
                requires_action=False,
                requires_reply=False,
                reasoning="Started from the user's correction.",
                recommendation="Review the corrected classification.",
                ai_model="user-correction",
                prompt_version="feedback-v1",
            )

        if correction_type == "main_category":
            category = _category(db, value)
            updated.main_category = category.name
            email.categories = [category]
        elif correction_type == "document_type":
            normalized = normalize_concept(value)
            doc_type = db.scalar(select(DocumentType).where(DocumentType.normalized_name == normalized).limit(1))
            if doc_type is None:
                doc_type = DocumentType(name=value, normalized_name=normalized)
                db.add(doc_type)
                db.flush()
                db.add(KnowledgeHistory(concept_type="document_type", concept_id=doc_type.id, action="created_from_user_correction", new_value=value, source_email_id=email.id))
            updated.document_type = doc_type.name
        elif correction_type in {"importance_score", "urgency_score"}:
            try:
                score = int(value)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Importance and urgency scores must be integers from 0 to 100") from exc
            if not 0 <= score <= 100:
                raise HTTPException(status_code=422, detail="Importance and urgency scores must be integers from 0 to 100")
            setattr(updated, correction_type, score)
        elif correction_type in {"requires_action", "requires_reply"}:
            setattr(updated, correction_type, _bool_value(value))
        db.add(updated)

    feedback = KnowledgeFeedback(
        email_id=email.id,
        correction_type=correction_type,
        previous_value=previous,
        corrected_value=value,
        user_feedback=correction.feedback,
    )
    db.add(feedback)
    email.ai_processed_hash = email.content_hash
    db.flush()
    response = FeedbackResponse(feedback_id=feedback.id, email_id=email.id, message="Correction saved for future learning.")
    db.commit()
    return response
