from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Classification, Email, KnowledgeFeedback, KnowledgeHistory
from app.schemas.ai import EmailCorrection
from app.schemas.dashboard import FeedbackResponse
from app.services.knowledge.labels import (
    USER_CORRECTION_MODEL,
    apply_labels,
    concept_name,
    ensure_concept,
    find_concept,
    replace_label,
    store_user_edits,
    user_edits,
)
from app.services.knowledge.resolver import normalize_concept

router = APIRouter(prefix="/emails", tags=["email feedback"])

LABEL_CORRECTIONS = {"main_category", "document_type", "keyword", "entity"}


def _bool_value(value: str) -> bool:
    normalized = value.strip().casefold()
    if normalized in {"true", "yes", "1"}:
        return True
    if normalized in {"false", "no", "0"}:
        return False
    raise HTTPException(status_code=422, detail="Boolean corrections must be true or false")


def _score(value: str) -> int:
    try:
        score = int(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Importance and urgency scores must be integers from 0 to 100") from exc
    if not 0 <= score <= 100:
        raise HTTPException(status_code=422, detail="Importance and urgency scores must be integers from 0 to 100")
    return score


def _next_classification(email: Email) -> Classification:
    """A copy of the latest analysis that records this correction (history stays intact)."""
    latest = max(email.classifications, key=lambda item: item.id) if email.classifications else None
    if latest is None:
        return Classification(
            email=email, main_category="Other", importance_score=0, urgency_score=0, confidence=1.0,
            requires_action=False, requires_reply=False, reasoning="Started from the user's correction.",
            recommendation="Review the corrected classification.", ai_model=USER_CORRECTION_MODEL,
            prompt_version="feedback-v2", extracted_data={},
        )
    return Classification(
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
        reasoning=latest.reasoning,
        recommendation=latest.recommendation,
        ai_model=USER_CORRECTION_MODEL,
        prompt_version="feedback-v2",
        extracted_data=dict(latest.extracted_data or {}),
    )


@router.post("/{email_id}/feedback", response_model=FeedbackResponse, status_code=201, summary="Record a user correction")
def correct_email(
    email_id: int,
    correction: EmailCorrection,
    db: Session = Depends(get_db),
) -> FeedbackResponse:
    """Correct one field of one email.

    Category, document type, keyword, and entity corrections edit the email's
    own raw labels and map them onto a concept of the email's account (created
    as the user's own when missing), so later AI organization and analysis keep
    them. Scores and flags are saved on a new analysis entry. Every correction
    is also recorded so that a later reanalysis of the email replays it.
    """
    email = db.get(Email, email_id)
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")

    previous = correction.previous_value
    correction_type = correction.correction_type
    value = " ".join(correction.corrected_value.split())
    updated = _next_classification(email)
    edits = user_edits(updated)

    if correction_type in LABEL_CORRECTIONS:
        if not normalize_concept(value):
            raise HTTPException(status_code=422, detail="Enter a value containing letters or numbers")
        existed = find_concept(db, correction_type, value, email.account_id) is not None
        concept = ensure_concept(
            db, correction_type, value, account_id=email.account_id, user_defined=True,
            description="Created from an explicit user correction.",
        )
        if not existed:
            db.add(KnowledgeHistory(
                concept_type=correction_type, concept_id=concept.id, action="created_from_user_correction",
                new_value=concept_name(concept), reason="User corrected an email.", source_email_id=email.id,
            ))
        entity_type = getattr(concept, "entity_type", None)
        replace_label(db, email, correction_type, previous, value, entity_type=entity_type)
        edits["labels"] = [
            op for op in edits["labels"]
            if not (op.get("type") == correction_type and normalize_concept(op.get("new") or "") == normalize_concept(previous or ""))
        ] + [{"type": correction_type, "old": previous, "new": value, "entity_type": entity_type}]
    elif correction_type in {"importance_score", "urgency_score"}:
        setattr(updated, correction_type, _score(value))
        edits["values"][correction_type] = getattr(updated, correction_type)
    else:
        setattr(updated, correction_type, _bool_value(value))
        edits["values"][correction_type] = getattr(updated, correction_type)

    updated.reasoning = f"Updated by user correction: {correction.feedback or value}"
    store_user_edits(updated, edits)
    db.add(updated)
    db.flush()
    # Rebuild this email's links from its (corrected) labels.
    apply_labels(db, email_ids=[email.id])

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
