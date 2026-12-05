"""Multiple Gmail accounts, real attachments, and entities as raw labels.

- ``gmail_accounts``: one row per connected mailbox. The existing mailbox
  becomes account 1 (its import state is already sync_state row 1, and its
  token stays at the configured token file). Existing emails and cleanup
  groups are assigned to it.
- ``attachments.is_inline`` marks images shown inside the email body.
  Existing image attachments without a usable filename are marked inline as a
  best guess; a full refresh recomputes this exactly. ``emails.has_attachments``
  now means "has at least one real attachment".
- Entities join the raw-label pipeline: ``extracted_labels`` gets the entity
  type and whether the entity sent the email, existing email-entity links are
  copied into it, and pending entity review candidates are superseded.
"""

import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

from app.core.config import get_settings
from app.models import GmailAccount

revision = "0009_accounts_attachments_entities"
down_revision = "0008_entity_recap"
branch_labels = None
depends_on = None


def _normalize(value: str) -> str:
    value = value.casefold().strip().replace("_", " ")
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))


def _columns(bind, table: str) -> set[str]:
    return {column["name"] for column in inspect(bind).get_columns(table)}


def _add(bind, table: str, column: sa.Column) -> None:
    if column.name not in _columns(bind, table):
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    GmailAccount.__table__.create(bind=bind, checkfirst=True)
    # SQLite accepts a foreign key on ADD COLUMN when the default is NULL.
    # Alembic's helper refuses it, and batch mode would rebuild the emails
    # table and drop its full-text-search triggers, so use plain SQL.
    for table in ("emails", "cleanup_proposals"):
        if "account_id" not in _columns(bind, table):
            op.execute(f"ALTER TABLE {table} ADD COLUMN account_id INTEGER REFERENCES gmail_accounts (id) ON DELETE CASCADE")
    _add(bind, "attachments", sa.Column("is_inline", sa.Boolean(), nullable=False, server_default="0"))
    _add(bind, "extracted_labels", sa.Column("entity_type", sa.String(length=40), nullable=True))
    _add(bind, "extracted_labels", sa.Column("is_sender", sa.Boolean(), nullable=False, server_default="0"))
    _add(bind, "entities", sa.Column("user_defined", sa.Boolean(), nullable=False, server_default="0"))
    existing_indexes = {index["name"] for index in inspect(bind).get_indexes("emails")}
    if "ix_emails_account_id" not in existing_indexes:
        op.create_index("ix_emails_account_id", "emails", ["account_id"])

    # The mailbox connected so far becomes account 1.
    has_accounts = bind.execute(text("SELECT 1 FROM gmail_accounts LIMIT 1")).first()
    state = bind.execute(text("SELECT account_email FROM sync_state WHERE id = 1")).first()
    has_emails = bind.execute(text("SELECT 1 FROM emails LIMIT 1")).first()
    if not has_accounts and (state is not None or has_emails is not None):
        email = (state[0] if state and state[0] else None) or "connected-account@unknown"
        bind.execute(
            text("INSERT INTO gmail_accounts (id, email, token_file) VALUES (1, :email, :token)"),
            {"email": email, "token": get_settings().gmail_token_file},
        )
    if bind.execute(text("SELECT 1 FROM gmail_accounts WHERE id = 1")).first():
        bind.execute(text("UPDATE emails SET account_id = 1 WHERE account_id IS NULL"))
        bind.execute(text("UPDATE cleanup_proposals SET account_id = 1 WHERE account_id IS NULL"))

    # Best guess for existing data: nameless or image-only parts were body images.
    bind.execute(text(
        "UPDATE attachments SET is_inline = 1 WHERE mime_type LIKE 'image/%' "
        "AND (filename = '' OR filename LIKE 'image0%' OR filename LIKE 'Outlook-%')"
    ))
    bind.execute(text(
        "UPDATE emails SET has_attachments = CASE WHEN EXISTS ("
        "SELECT 1 FROM attachments a WHERE a.email_id = emails.id AND a.is_inline = 0) THEN 1 ELSE 0 END"
    ))

    # Entities become raw labels, like categories and keywords.
    already = bind.execute(text("SELECT 1 FROM extracted_labels WHERE label_type = 'entity' LIMIT 1")).first()
    if already is None:
        rows = [
            {
                "email_id": email_id, "name": name[:220], "normalized": _normalize(name)[:240],
                "entity_type": entity_type, "is_sender": bool(is_primary),
            }
            for email_id, name, entity_type, is_primary in bind.execute(text(
                "SELECT ee.email_id, e.name, e.entity_type, ee.is_primary FROM email_entities ee "
                "JOIN entities e ON e.id = ee.entity_id"
            ))
            if name and _normalize(name)
        ]
        if rows:
            bind.execute(
                text(
                    "INSERT INTO extracted_labels (email_id, label_type, name, normalized_name, entity_type, is_sender) "
                    "VALUES (:email_id, 'entity', :name, :normalized, :entity_type, :is_sender)"
                ),
                rows,
            )
    bind.execute(text(
        "UPDATE entities SET user_defined = 1 WHERE id IN (SELECT concept_id FROM knowledge_history "
        "WHERE concept_type = 'entity' AND action IN ('created_by_user', 'created_by_user_review', 'renamed_by_user'))"
    ))
    bind.execute(text(
        "UPDATE knowledge_candidates SET status = 'superseded' WHERE status = 'pending_review' AND concept_type = 'entity'"
    ))


def downgrade() -> None:
    # The account columns and table stay: SQLite cannot drop a foreign-key
    # column in place, and dropping gmail_accounts could cascade-delete emails.
    # Older code ignores them.
    bind = op.get_bind()
    bind.execute(text("DELETE FROM extracted_labels WHERE label_type = 'entity'"))
    for table, column in (
        ("entities", "user_defined"), ("extracted_labels", "is_sender"), ("extracted_labels", "entity_type"),
        ("attachments", "is_inline"),
    ):
        if column in _columns(bind, table):
            op.drop_column(table, column)
