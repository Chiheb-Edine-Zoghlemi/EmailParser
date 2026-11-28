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
    pending_review_count: int
    new_discoveries_count: int
    recent_candidates: list[KnowledgeCandidateResponse]


class KnowledgeConceptResponse(BaseModel):
    id: int
    name: str
    description: str | None = None
    email_count: int = 0


class KnowledgeConceptCreate(BaseModel):
    name: str = Field(min_length=1, max_length=220)
    description: str | None = Field(default=None, max_length=1000)


class KnowledgeConceptUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=220)
    description: str | None = Field(default=None, max_length=1000)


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
    reasoning: str | None = None
    recommendation: str | None = None
    confidence: float | None = None
    deadline: datetime | None = None
    extracted_data: dict = Field(default_factory=dict)
    classification_history: list[dict] = Field(default_factory=list)


class EmailSearchResponse(BaseModel):
    items: list[EmailListItem]
    total: int
    page: int
    page_size: int
