from datetime import datetime

from pydantic import BaseModel, Field


class CleanupEmailSample(BaseModel):
    id: int
    subject: str
    sender_name: str | None
    sender_email: str
    received_at: datetime | None
    importance_score: int


class CleanupProposalItem(BaseModel):
    id: int
    group_name: str
    reason: str
    recommended_action: str
    confidence: float | None
    status: str
    email_count: int
    samples: list[CleanupEmailSample] = Field(default_factory=list)
    sender_email: str | None = None


class CleanupProposalList(BaseModel):
    items: list[CleanupProposalItem]


class CleanupScanResponse(BaseModel):
    created: int
    message: str


class CleanupActionResponse(BaseModel):
    proposal_id: int
    status: str
    succeeded: int
    failed: int
    message: str


class CleanupHistoryItem(BaseModel):
    id: int
    proposal_id: int | None
    email_id: int | None
    action: str
    result: str
    approved_by_user: bool
    created_at: datetime
    details: dict = Field(default_factory=dict)


class CleanupHistoryResponse(BaseModel):
    items: list[CleanupHistoryItem]
