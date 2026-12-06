from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Column,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.types import UTCDateTime


email_categories = Table(
    "email_categories",
    Base.metadata,
    Column("email_id", ForeignKey("emails.id", ondelete="CASCADE"), primary_key=True),
    Column("category_id", ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True),
    Column("confidence", Float, nullable=True),
    Column("source", String(32), nullable=False, default="ai"),
)

email_entities = Table(
    "email_entities",
    Base.metadata,
    Column("email_id", ForeignKey("emails.id", ondelete="CASCADE"), primary_key=True),
    Column("entity_id", ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True),
    Column("confidence", Float, nullable=True),
    Column("is_primary", Boolean, nullable=False, default=False),
)

email_keywords = Table(
    "email_keywords",
    Base.metadata,
    Column("email_id", ForeignKey("emails.id", ondelete="CASCADE"), primary_key=True),
    Column("keyword_id", ForeignKey("keywords.id", ondelete="CASCADE"), primary_key=True),
    Column("confidence", Float, nullable=True),
    Column("source", String(32), nullable=False, default="ai"),
)

cleanup_proposal_emails = Table(
    "cleanup_proposal_emails",
    Base.metadata,
    Column("proposal_id", ForeignKey("cleanup_proposals.id", ondelete="CASCADE"), primary_key=True),
    Column("email_id", ForeignKey("emails.id", ondelete="CASCADE"), primary_key=True),
)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class GmailAccount(Base, TimestampMixin):
    """A connected Gmail mailbox. Its import state is the SyncState row with the same id."""

    __tablename__ = "gmail_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    # OAuth token file, relative to the project root unless absolute.
    token_file: Mapped[str] = mapped_column(String(500), nullable=False)
    # The user allowed cleanup actions (archive, mark read, trash) for this mailbox.
    allow_modifications: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)


class MailThread(Base, TimestampMixin):
    __tablename__ = "threads"
    # Gmail thread ids are only unique within one mailbox.
    __table_args__ = (Index("uq_threads_account_thread", "account_id", "gmail_thread_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    gmail_thread_id: Mapped[str] = mapped_column(String(160), index=True)
    subject: Mapped[str | None] = mapped_column(String(998))
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_message_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_message_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    emails: Mapped[list["Email"]] = relationship(back_populates="thread")


class Sender(Base, TimestampMixin):
    __tablename__ = "senders"

    id: Mapped[int] = mapped_column(primary_key=True)
    email_address: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(320))
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    entity: Mapped["Entity | None"] = relationship(back_populates="senders")
    emails: Mapped[list["Email"]] = relationship(back_populates="sender")
    patterns: Mapped[list["SenderPattern"]] = relationship(back_populates="sender", cascade="all, delete-orphan")


class Email(Base, TimestampMixin):
    __tablename__ = "emails"
    __table_args__ = (
        Index("ix_emails_received_at", "received_at"),
        Index("ix_emails_thread_id", "thread_id"),
        Index("ix_emails_content_hash", "content_hash"),
        # Gmail message ids are only unique within one mailbox.
        Index("uq_emails_account_gmail", "account_id", "gmail_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    gmail_id: Mapped[str] = mapped_column(String(160), index=True)
    # Removing an account removes its emails (and, through cascades, their analysis).
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    thread_id: Mapped[int | None] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"))
    sender_id: Mapped[int | None] = mapped_column(ForeignKey("senders.id", ondelete="SET NULL"), index=True)
    sender_email: Mapped[str] = mapped_column(String(320), default="", nullable=False, index=True)
    sender_name: Mapped[str | None] = mapped_column(String(320))
    recipient: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(998), default="", nullable=False)
    body_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    body_html: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    snippet: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_in_inbox: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Moved to the Gmail trash by a Cleanup action that can still be undone;
    # kept (with its analysis) but hidden from the archive views.
    is_trashed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False, index=True)
    has_attachments: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    gmail_labels: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    # Newsletter headers: how to unsubscribe and which mailing list sent it.
    list_unsubscribe: Mapped[str | None] = mapped_column(Text)
    list_unsubscribe_one_click: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    list_id: Mapped[str | None] = mapped_column(String(300))
    sync_generation: Mapped[str | None] = mapped_column(String(36), index=True)
    ai_processed_hash: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now(), onupdate=func.now())

    thread: Mapped["MailThread | None"] = relationship(back_populates="emails")
    sender: Mapped["Sender | None"] = relationship(back_populates="emails")
    classifications: Mapped[list["Classification"]] = relationship(
        # Newest first by id: several analyses or corrections can share one second.
        back_populates="email", cascade="all, delete-orphan", order_by="Classification.id.desc()"
    )
    attachments: Mapped[list["Attachment"]] = relationship(back_populates="email", cascade="all, delete-orphan")
    categories: Mapped[list["Category"]] = relationship(secondary=email_categories, back_populates="emails")
    entities: Mapped[list["Entity"]] = relationship(secondary=email_entities, back_populates="emails")
    keywords: Mapped[list["Keyword"]] = relationship(secondary=email_keywords, back_populates="emails")
    extracted_labels: Mapped[list["ExtractedLabel"]] = relationship(
        back_populates="email", cascade="all, delete-orphan"
    )


class Classification(Base, TimestampMixin):
    __tablename__ = "classifications"
    __table_args__ = (
        Index("ix_classifications_importance", "importance_score"),
        Index("ix_classifications_urgency", "urgency_score"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int] = mapped_column(ForeignKey("emails.id", ondelete="CASCADE"), index=True)
    main_category: Mapped[str | None] = mapped_column(String(80), index=True)
    subcategory: Mapped[str | None] = mapped_column(String(100), index=True)
    document_type: Mapped[str | None] = mapped_column(String(100), index=True)
    importance_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    urgency_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    requires_action: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requires_reply: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deadline: Mapped[datetime | None] = mapped_column(UTCDateTime())
    summary: Mapped[str | None] = mapped_column(Text)
    reasoning: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str | None] = mapped_column(Text)
    ai_model: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    extracted_data: Mapped[dict | None] = mapped_column(JSON)
    email: Mapped["Email"] = relationship(back_populates="classifications")


class Category(Base, TimestampMixin):
    __tablename__ = "categories"
    # Each mailbox has its own list: the same name can exist once per account.
    __table_args__ = (Index("uq_categories_account_name", "account_id", "normalized_name", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_type: Mapped[str] = mapped_column(String(24), default="main", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)
    # Created or edited by the user: AI organization keeps it and never renames it.
    user_defined: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    # Emails in this category are never suggested for cleanup.
    protected: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    parent: Mapped["Category | None"] = relationship(remote_side="Category.id", back_populates="children")
    children: Mapped[list["Category"]] = relationship(back_populates="parent")
    emails: Mapped[list["Email"]] = relationship(secondary=email_categories, back_populates="categories")


class Entity(Base, TimestampMixin):
    __tablename__ = "entities"
    __table_args__ = (Index("uq_entities_account_name", "account_id", "normalized_name", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(220), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), default="company", nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Created or edited by the user: AI organization keeps it and never renames it.
    user_defined: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    # AI recap of why the user gets these emails, saved until new emails arrive.
    recap: Mapped[str | None] = mapped_column(Text)
    recap_reasons: Mapped[list[dict] | None] = mapped_column(JSON)
    recap_email_count: Mapped[int | None] = mapped_column(Integer)
    recap_generated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    emails: Mapped[list["Email"]] = relationship(secondary=email_entities, back_populates="entities")
    senders: Mapped[list["Sender"]] = relationship(back_populates="entity")


class Keyword(Base, TimestampMixin):
    __tablename__ = "keywords"
    __table_args__ = (Index("uq_keywords_account_name", "account_id", "normalized_keyword", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_keyword: Mapped[str] = mapped_column(String(120), index=True)
    keyword_type: Mapped[str] = mapped_column(String(40), default="topic", nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    user_defined: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    emails: Mapped[list["Email"]] = relationship(secondary=email_keywords, back_populates="keywords")


class DocumentType(Base, TimestampMixin):
    __tablename__ = "document_types"
    __table_args__ = (Index("uq_document_types_account_name", "account_id", "normalized_name", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(140), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    user_defined: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)


class ExtractedLabel(Base, TimestampMixin):
    """A label exactly as the AI extracted it from one email.

    Only the latest analysis of each email is kept. The Knowledge Center maps
    these raw labels onto a smaller set of concepts (categories, keywords, and
    document types) through concept names and aliases.
    """

    __tablename__ = "extracted_labels"
    __table_args__ = (Index("ix_extracted_labels_type_name", "label_type", "normalized_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int] = mapped_column(ForeignKey("emails.id", ondelete="CASCADE"), index=True)
    # Uses the same values as ConceptAlias.concept_type: main_category, keyword, document_type, entity.
    label_type: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(240), nullable=False)
    # Entities only: company, person, ... as extracted, and whether it sent the email.
    entity_type: Mapped[str | None] = mapped_column(String(40))
    is_sender: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    email: Mapped["Email"] = relationship(back_populates="extracted_labels")


class RejectedLabel(Base, TimestampMixin):
    """A raw label the user dismissed: it leaves New discoveries and AI organization skips it."""

    __tablename__ = "rejected_labels"
    __table_args__ = (Index("uq_rejected_labels", "account_id", "label_type", "normalized_name", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    label_type: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(240), nullable=False)


class Attachment(Base, TimestampMixin):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int] = mapped_column(ForeignKey("emails.id", ondelete="CASCADE"), index=True)
    gmail_attachment_id: Mapped[str | None] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(200))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    # Image shown inside the email body (logo, signature), not a real file.
    is_inline: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    email: Mapped["Email"] = relationship(back_populates="attachments")


class ConceptAlias(Base, TimestampMixin):
    """A raw label pointed at a concept, within the concept's own account."""

    __tablename__ = "concept_aliases"
    __table_args__ = (UniqueConstraint("concept_type", "concept_id", "alias", name="uq_concept_alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    concept_type: Mapped[str] = mapped_column(String(40), index=True)
    concept_id: Mapped[int] = mapped_column(Integer, index=True)
    alias: Mapped[str] = mapped_column(String(220), nullable=False)
    language: Mapped[str | None] = mapped_column(String(12))
    confidence: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32), default="user", nullable=False)


class KnowledgeRelationship(Base, TimestampMixin):
    __tablename__ = "knowledge_relationships"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_concept_type: Mapped[str] = mapped_column(String(40), index=True)
    source_concept_id: Mapped[int] = mapped_column(Integer, index=True)
    target_concept_type: Mapped[str] = mapped_column(String(40), index=True)
    target_concept_id: Mapped[int] = mapped_column(Integer, index=True)
    relationship_type: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float | None] = mapped_column(Float)
    created_by: Mapped[str] = mapped_column(String(24), default="system", nullable=False)


class KnowledgeCandidate(Base, TimestampMixin):
    __tablename__ = "knowledge_candidates"
    __table_args__ = (Index("ix_knowledge_candidates_status", "status", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_name: Mapped[str] = mapped_column(String(220), nullable=False)
    concept_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    source_email_id: Mapped[int | None] = mapped_column(ForeignKey("emails.id", ondelete="SET NULL"))
    proposed_match_id: Mapped[int | None] = mapped_column(Integer)
    parent_concept_id: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[float | None] = mapped_column(Float)
    evidence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="pending_review", nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class KnowledgeHistory(Base, TimestampMixin):
    __tablename__ = "knowledge_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    concept_type: Mapped[str] = mapped_column(String(40), index=True)
    concept_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(40))
    previous_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    source_email_id: Mapped[int | None] = mapped_column(ForeignKey("emails.id", ondelete="SET NULL"))


class KnowledgeFeedback(Base, TimestampMixin):
    __tablename__ = "knowledge_feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int | None] = mapped_column(ForeignKey("emails.id", ondelete="SET NULL"), index=True)
    correction_type: Mapped[str] = mapped_column(String(48), index=True)
    previous_value: Mapped[str | None] = mapped_column(Text)
    corrected_value: Mapped[str | None] = mapped_column(Text)
    user_feedback: Mapped[str | None] = mapped_column(Text)


class SenderPattern(Base, TimestampMixin):
    __tablename__ = "sender_patterns"

    id: Mapped[int] = mapped_column(primary_key=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("senders.id", ondelete="CASCADE"), index=True)
    pattern_description: Mapped[str] = mapped_column(Text)
    pattern_type: Mapped[str] = mapped_column(String(40), index=True)
    confidence: Mapped[float | None] = mapped_column(Float)
    example_email_id: Mapped[int | None] = mapped_column(ForeignKey("emails.id", ondelete="SET NULL"))
    sender: Mapped["Sender"] = relationship(back_populates="patterns")


class CleanupProposal(Base, TimestampMixin):
    __tablename__ = "cleanup_proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_name: Mapped[str] = mapped_column(String(200), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    recommended_action: Mapped[str] = mapped_column(String(40), default="review", nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32), default="proposed", nullable=False, index=True)
    # Each group belongs to one mailbox, so archiving uses that account's access.
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    # Who the group is about: "entity:<id>" or "address:<email>".
    sender_key: Mapped[str | None] = mapped_column(String(400), index=True)
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    # newsletter or promotions
    kind: Mapped[str] = mapped_column(String(32), default="promotions", server_default="promotions", nullable=False)
    snoozed_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    emails: Mapped[list["Email"]] = relationship(secondary=cleanup_proposal_emails)


class CleanupExclusion(Base, TimestampMixin):
    """A sender the user never wants suggested for cleanup."""

    __tablename__ = "cleanup_exclusions"
    __table_args__ = (UniqueConstraint("account_id", "sender_key", name="uq_cleanup_exclusion"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"))
    sender_key: Mapped[str] = mapped_column(String(400), nullable=False)
    label: Mapped[str] = mapped_column(String(300), nullable=False)


class CleanupRule(Base, TimestampMixin):
    """"Always do this": applied to matching emails after every import."""

    __tablename__ = "cleanup_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    sender_key: Mapped[str] = mapped_column(String(400), nullable=False)
    label: Mapped[str] = mapped_column(String(300), nullable=False)
    # archive, mark_read, or trash
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    min_age_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    applied_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ActionHistory(Base, TimestampMixin):
    __tablename__ = "action_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int | None] = mapped_column(ForeignKey("emails.id", ondelete="SET NULL"), index=True)
    proposal_id: Mapped[int | None] = mapped_column(ForeignKey("cleanup_proposals.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    result: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    approved_by_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # One user action (or rule run) over many emails shares a batch id, so it can be undone together.
    batch_id: Mapped[str | None] = mapped_column(String(36), index=True)
    undone_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class UserRule(Base, TimestampMixin):
    __tablename__ = "user_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    conditions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    actions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)


class SyncState(Base):
    """Import progress for one Gmail account; ``id`` equals ``GmailAccount.id``."""

    __tablename__ = "sync_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_email: Mapped[str | None] = mapped_column(String(320))
    history_id: Mapped[str | None] = mapped_column(String(100))
    full_sync_page_token: Mapped[str | None] = mapped_column(Text)
    full_sync_generation: Mapped[str | None] = mapped_column(String(36))
    full_sync_base_history_id: Mapped[str | None] = mapped_column(String(100))
    incremental_sync_start_history_id: Mapped[str | None] = mapped_column(String(100))
    incremental_sync_page_token: Mapped[str | None] = mapped_column(Text)
    incremental_sync_latest_history_id: Mapped[str | None] = mapped_column(String(100))
    last_successful_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(32), default="disconnected", nullable=False)
    # Outcome of the latest import attempt, shown per account in Settings.
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_result: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now(), onupdate=func.now())


class ProcessingJob(Base, TimestampMixin):
    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_processing_jobs_status", "status", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False)
    total_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now(), onupdate=func.now())
