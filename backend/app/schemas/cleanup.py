from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CleanupAction = Literal["archive", "mark_read", "trash"]


class CleanupEmailSample(BaseModel):
    id: int
    subject: str
    sender_name: str | None
    sender_email: str
    received_at: datetime | None
    is_read: bool = True


class CleanupProposalItem(BaseModel):
    id: int
    group_name: str
    kind: str
    status: str
    account_id: int | None = None
    account_email: str | None = None
    # The account allows cleanup actions and its sign-in has the permission.
    can_modify: bool = False
    email_count: int
    unread_count: int
    inbox_share: float = 0  # percent of the account's inbox
    recent_opened: int = 0
    recent_total: int = 0
    addresses: list[str] = Field(default_factory=list)
    can_unsubscribe: bool = False
    one_click_unsubscribe: bool = False
    entity_id: int | None = None
    samples: list[CleanupEmailSample] = Field(default_factory=list)


class CleanupProposalList(BaseModel):
    items: list[CleanupProposalItem]


class CleanupScanResponse(BaseModel):
    created: int
    updated: int = 0
    message: str


class CleanupApplyRequest(BaseModel):
    action: CleanupAction
    # Only these emails of the group; empty means the whole group.
    email_ids: list[int] | None = None


class CleanupActionResponse(BaseModel):
    proposal_id: int
    status: str
    batch_id: str | None = None
    succeeded: int
    skipped: int = 0
    failed: int
    message: str


class CleanupUnsubscribeResponse(BaseModel):
    method: Literal["one_click", "link", "mailto"]
    url: str
    message: str


class CleanupRuleRequest(BaseModel):
    action: CleanupAction = "archive"
    min_age_days: int = Field(default=30, ge=1, le=3650)


class CleanupRuleItem(BaseModel):
    id: int
    label: str
    account_id: int | None = None
    account_email: str | None = None
    action: str
    min_age_days: int
    enabled: bool
    applied_count: int
    last_run_at: datetime | None = None
    created_at: datetime | None = None


class CleanupRuleUpdate(BaseModel):
    enabled: bool | None = None
    action: CleanupAction | None = None
    min_age_days: int | None = Field(default=None, ge=1, le=3650)


class CleanupBatch(BaseModel):
    """One user action or rule run over many emails."""

    batch_id: str
    action: str
    group_name: str | None = None
    account_email: str | None = None
    by_rule: bool = False
    succeeded: int
    failed: int
    created_at: datetime
    undone_at: datetime | None = None
    can_undo: bool = False
    subjects: list[str] = Field(default_factory=list)


class CleanupHistoryResponse(BaseModel):
    items: list[CleanupBatch]


class CleanupDismissedItem(BaseModel):
    id: int
    kind: Literal["never", "snoozed"]
    label: str
    account_email: str | None = None
    until: datetime | None = None
    created_at: datetime | None = None


class CleanupDismissedResponse(BaseModel):
    items: list[CleanupDismissedItem]
