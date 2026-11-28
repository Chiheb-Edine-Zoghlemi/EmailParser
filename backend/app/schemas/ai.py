from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExtractedEntity(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    entity_type: Literal["company", "brand", "government", "person", "organization", "service", "other"] = "company"
    description: str | None = Field(default=None, max_length=500)
    confidence: float = Field(ge=0, le=1)


class EmailExtraction(BaseModel):
    main_category: str = Field(min_length=1, max_length=80)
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


class CategoryReanalysis(BaseModel):
    main_category: str
    confidence: float = 0.5


class KeywordReanalysis(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    confidence: float = 0.5


class DocumentTypeReanalysis(BaseModel):
    document_type: str | None = None
    confidence: float = 0.5


class CategoryReanalysisItem(BaseModel):
    email_id: int
    main_category: str
    confidence: float = 0.5


class CategoryReanalysisBatch(BaseModel):
    results: list[CategoryReanalysisItem] = Field(default_factory=list)


class KeywordReanalysisItem(BaseModel):
    email_id: int
    keywords: list[str] = Field(default_factory=list, max_length=12)
    confidence: float = 0.5


class KeywordReanalysisBatch(BaseModel):
    results: list[KeywordReanalysisItem] = Field(default_factory=list)


class DocumentTypeReanalysisItem(BaseModel):
    email_id: int
    document_type: str | None = None
    confidence: float = 0.5


class DocumentTypeReanalysisBatch(BaseModel):
    results: list[DocumentTypeReanalysisItem] = Field(default_factory=list)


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
