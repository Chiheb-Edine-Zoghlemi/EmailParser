from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DashboardStats(BaseModel):
    total_emails: int = 0
    inbox_emails: int = 0
    unread_emails: int = 0
    important_emails: int = 0
    document_emails: int = 0
    emails_requiring_action: int = 0
    cleanup_proposals: int = 0
    unclassified_emails: int = 0
    pending_knowledge_reviews: int = 0
    classification_coverage: float = 0


class CategorySummary(BaseModel):
    id: int
    name: str
    total_emails: int
    unread_emails: int

    model_config = ConfigDict(from_attributes=True)


class ExplorerItem(BaseModel):
    key: str
    name: str
    total_emails: int
    unread_emails: int


class ExplorerResponse(BaseModel):
    kind: str
    items: list[ExplorerItem]


class JobSummary(BaseModel):
    id: int
    job_type: str
    status: str
    total_items: int
    completed_items: int
    failed_items: int
    message: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DashboardResponse(BaseModel):
    stats: DashboardStats
    categories: list[CategorySummary]
    latest_job: JobSummary | None = None
    last_successful_sync_at: datetime | None = None
    generated_at: datetime


class JobStartResponse(BaseModel):
    job_id: int


class GmailStatusResponse(BaseModel):
    connected: bool
    credentials_configured: bool
    account_email: str | None = None
    status: str = "disconnected"
    last_successful_sync_at: datetime | None = None


class StartSyncRequest(BaseModel):
    full_resync: bool = False
    continue_sync: bool = False
    # Empty: import every signed-in account, one after another.
    account_id: int | None = None


class AccountResponse(BaseModel):
    id: int
    email: str
    signed_in: bool
    status: str
    last_successful_sync_at: datetime | None = None
    resume_available: bool = False
    # Outcome of the latest import attempt.
    last_attempt_at: datetime | None = None
    last_result: str | None = None
    last_error: str | None = None
    allow_modifications: bool = False
    can_modify: bool = False
    email_count: int = 0
    unread_count: int = 0
    created_at: datetime | None = None


class KnowledgeCandidateResponse(BaseModel):
    id: int
    candidate_name: str
    concept_type: str
    description: str | None = None
    source_email_id: int | None = None
    proposed_match_id: int | None = None
    confidence: float | None = None
    evidence: str | None = None
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class KnowledgeSummaryResponse(BaseModel):
    category_count: int
    entity_count: int
    keyword_count: int
    document_type_count: int
    # Raw labels no concept claims yet, across categories, keywords, and document types.
    unassigned_label_count: int
    pending_entity_review_count: int


class KnowledgeConceptResponse(BaseModel):
    id: int
    name: str
    description: str | None = None
    email_count: int = 0
    user_defined: bool = False
    # Entities only: company, person, ...
    entity_type: str | None = None
    # Categories only: never suggested for cleanup.
    protected: bool | None = None


class KnowledgeLabelItem(BaseModel):
    name: str
    email_count: int
    # How the label is matched: "user" (assigned by you), "name" (same name as
    # the concept), or "ai" (placed by AI organization). None when unassigned.
    assigned_by: str | None = None


class KnowledgeConceptDetail(KnowledgeConceptResponse):
    labels: list[KnowledgeLabelItem] = Field(default_factory=list)


class KnowledgeSectionResponse(BaseModel):
    section: str
    # The account these lists belong to (each account has its own knowledge).
    account_id: int | None = None
    concepts: list[KnowledgeConceptDetail]
    discoveries: list[KnowledgeLabelItem]
    # Labels the user dismissed from New discoveries; restorable.
    rejected: list[KnowledgeLabelItem] = Field(default_factory=list)
    label_count: int
    assigned_label_count: int


class AssignLabelResponse(BaseModel):
    status: str
    concept_id: int | None = None
    affected_emails: int


class KnowledgeConceptCreate(BaseModel):
    name: str = Field(min_length=1, max_length=220)
    description: str | None = Field(default=None, max_length=1000)
    entity_type: str | None = Field(default=None, max_length=40)


class KnowledgeConceptUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=220)
    description: str | None = Field(default=None, max_length=1000)
    entity_type: str | None = Field(default=None, max_length=40)
    protected: bool | None = None


class BulkConceptDelete(BaseModel):
    concept_ids: list[int] = Field(min_length=1, max_length=5000)


class BulkLabelAction(BaseModel):
    """Act on many New-discovery labels at once.

    ``confirm`` makes each label its own concept (same name) unless
    ``concept_id`` puts them all into one existing concept; ``reject``
    dismisses them; ``restore`` brings rejected labels back.
    """

    labels: list[str] = Field(min_length=1, max_length=5000)
    action: str = Field(pattern="^(confirm|reject|restore|unassign)$")
    concept_id: int | None = None


class BulkResult(BaseModel):
    status: str
    changed: int
    affected_emails: int = 0


class FacetItem(BaseModel):
    name: str
    email_count: int


class EmailFacetsResponse(BaseModel):
    """The values each email filter can take in one account, for pick lists."""

    categories: list[FacetItem]
    keywords: list[FacetItem]
    document_types: list[FacetItem]


class FeedbackResponse(BaseModel):
    feedback_id: int
    email_id: int
    message: str


class EmailListItem(BaseModel):
    id: int
    gmail_id: str
    sender_name: str | None
    sender_email: str
    subject: str
    preview: str
    received_at: datetime | None
    is_read: bool
    has_attachments: bool
    main_category: str | None = None
    document_type: str | None = None
    keywords: list[str] = Field(default_factory=list)
    importance_score: int = 0
    urgency_score: int = 0
    requires_action: bool = False
    requires_reply: bool = False


class EmailDetailResponse(EmailListItem):
    thread_id: str | None = None
    recipient: str | None = None
    body_text: str
    body_html: str = ""
    gmail_labels: list[str] = Field(default_factory=list)
    attachments: list[dict] = Field(default_factory=list)
    entities: list[dict] = Field(default_factory=list)
    summary: str | None = None
    reasoning: str | None = None
    recommendation: str | None = None
    confidence: float | None = None
    deadline: datetime | None = None
    extracted_data: dict = Field(default_factory=dict)
    classification_history: list[dict] = Field(default_factory=list)


class EntityItem(BaseModel):
    id: int
    name: str
    entity_type: str
    description: str | None = None
    email_count: int
    unread_count: int
    last_email_at: datetime | None = None
    aliases: list[str] = Field(default_factory=list)
    # Distinct sender addresses of this entity's emails.
    sender_count: int = 0


class EntityListResponse(BaseModel):
    items: list[EntityItem]


class EntitySender(BaseModel):
    email: str
    name: str | None = None
    email_count: int
    last_email_at: datetime | None = None
    # True when the AI marked this entity as the sender of these emails, not just mentioned.
    sends_as_entity: bool = False


class EntityCount(BaseModel):
    name: str
    email_count: int


class EntityDocument(BaseModel):
    email_id: int
    subject: str
    document_type: str
    received_at: datetime | None = None
    attachments: list[str] = Field(default_factory=list)


class EntityRecapResponse(BaseModel):
    summary: str
    reasons: list[dict] = Field(default_factory=list)
    generated_at: datetime | None = None
    email_count: int = 0
    # New emails arrived since the recap was written.
    stale: bool = False


class EntityDetailResponse(EntityItem):
    first_email_at: datetime | None = None
    senders: list[EntitySender] = Field(default_factory=list)
    categories: list[EntityCount] = Field(default_factory=list)
    document_types: list[EntityCount] = Field(default_factory=list)
    documents: list[EntityDocument] = Field(default_factory=list)
    keywords: list[EntityCount] = Field(default_factory=list)
    recap: EntityRecapResponse | None = None


class EmailSearchResponse(BaseModel):
    items: list[EmailListItem]
    total: int
    page: int
    page_size: int
