from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExtractedEntity(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    entity_type: Literal["company", "brand", "government", "person", "organization", "service", "other"] = "company"
    # "sender": the organization or person the email comes from; "mentioned": anyone else it is about.
    role: Literal["sender", "mentioned"] = "mentioned"
    description: str | None = Field(default=None, max_length=500)
    confidence: float = Field(ge=0, le=1)


class EntityRelationshipReason(BaseModel):
    kind: Literal[
        "purchase", "subscription", "account", "billing", "delivery", "travel", "newsletter",
        "marketing", "support", "security", "work", "personal", "other",
    ]
    detail: str = Field(min_length=1, max_length=200)


class EntityRecap(BaseModel):
    """Why the user receives email from or about one entity."""

    summary: str = Field(min_length=1, max_length=900)
    reasons: list[EntityRelationshipReason] = Field(default_factory=list, max_length=6)


class EmailExtraction(BaseModel):
    main_category: str = Field(min_length=1, max_length=80)
    summary: str | None = Field(default=None, max_length=600)
    document_type: str | None = Field(default=None, max_length=100)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    entities: list[ExtractedEntity] = Field(default_factory=list, max_length=8)
    importance_score: int = Field(ge=0, le=100)
    urgency_score: int = Field(ge=0, le=100)
    confidence: float = Field(ge=0, le=1)
    requires_action: bool
    requires_reply: bool
    deadline: datetime | None = None
    reasoning: str = Field(min_length=1, max_length=1200)
    recommendation: str = Field(min_length=1, max_length=500)
    amount: Decimal | None = None
    currency: str | None = Field(default=None, max_length=8)
    invoice_number: str | None = Field(default=None, max_length=100)
    order_number: str | None = Field(default=None, max_length=100)
    booking_reference: str | None = Field(default=None, max_length=100)
    transaction_date: datetime | None = None
    due_date: datetime | None = None
    travel_date: datetime | None = None
    payment_status: str | None = Field(default=None, max_length=100)


class BatchEmailExtraction(BaseModel):
    email_id: int
    extraction: EmailExtraction


class EmailExtractionBatch(BaseModel):
    results: list[BatchEmailExtraction] = Field(default_factory=list)


class ProposedGroup(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=300)


class GroupProposal(BaseModel):
    """First organization step: the small target list of concepts."""

    groups: list[ProposedGroup] = Field(default_factory=list)


class LabelAssignment(BaseModel):
    label_id: int
    group: str = Field(min_length=1, max_length=100)


class LabelAssignmentBatch(BaseModel):
    """Second organization step: which group each raw label belongs to."""

    assignments: list[LabelAssignment] = Field(default_factory=list)


class EntityAssignment(BaseModel):
    label_id: int
    # The known entity's exact name when it is the same thing, else a clean new name.
    entity: str = Field(min_length=1, max_length=200)
    entity_type: Literal["company", "brand", "government", "person", "organization", "service", "other"] = "company"


class EntityAssignmentBatch(BaseModel):
    """Which real-world entity each extracted entity name refers to."""

    assignments: list[EntityAssignment] = Field(default_factory=list)


class ConceptResolution(BaseModel):
    candidate_name: str
    concept_type: str
    decision: str
    matched_concept_id: int | None = None
    canonical_name: str | None = None
    suggested_alias: str | None = None
    confidence: float = 0
    reasoning: str = ""
    evidence: str = ""
    recommended_action: str = "review"


class ConceptResolutionBatch(BaseModel):
    resolutions: list[ConceptResolution] = Field(default_factory=list)


class EmailCorrection(BaseModel):
    correction_type: Literal[
        "main_category", "document_type", "importance_score", "urgency_score",
        "requires_action", "requires_reply", "entity", "keyword",
    ]
    corrected_value: str = Field(min_length=1, max_length=500)
    previous_value: str | None = Field(default=None, max_length=500)
    feedback: str | None = Field(default=None, max_length=1200)


class ReviewCandidateRequest(BaseModel):
    decision: Literal["create", "merge", "reject"]
    canonical_name: str | None = Field(default=None, max_length=220)


class StartClassificationRequest(BaseModel):
    full_reprocess: bool = False


class OrganizeRequest(BaseModel):
    # full: rebuild the whole list into a small set of groups.
    # new: only place labels that are not assigned yet.
    mode: Literal["full", "new"] = "full"


class AssignLabelRequest(BaseModel):
    label: str = Field(min_length=1, max_length=220)
    # Assign to an existing concept, create a new concept with this name, or
    # leave both empty to unassign the label.
    concept_id: int | None = None
    new_concept_name: str | None = Field(default=None, max_length=120)
