"""Cleanup redesign: newsletter headers, protected categories, per-account
permission, snooze and never-suggest, rules, and undoable action batches.

- ``emails``: List-Unsubscribe and List-Id headers (filled by the next import).
- ``categories.protected``: categories whose emails are never suggested.
  Categories the old name-based rule treated as sensitive start protected.
- ``gmail_accounts.allow_modifications``: cleanup actions are allowed per
  account. When ENABLE_GMAIL_MODIFICATIONS was on, existing accounts keep it.
- ``cleanup_proposals``: sender key, entity, kind, and snooze date.
- ``cleanup_exclusions`` and ``cleanup_rules``: new tables.
- ``action_history``: batch id and undo date.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

from app.core.config import get_settings
from app.models import CleanupExclusion, CleanupRule

revision = "0011_cleanup_redesign"
down_revision = "0010_ids_per_account"
branch_labels = None
depends_on = None

SENSITIVE_TERMS = (
    "personal", "professional", "work", "career", "finance", "financial", "bank", "payment", "invoice",
    "legal", "government", "immigration", "insurance", "medical", "health", "travel", "housing", "tax",
)


def _columns(bind, table: str) -> set[str]:
    return {column["name"] for column in inspect(bind).get_columns(table)}


def _add(bind, table: str, column: sa.Column) -> None:
    if column.name not in _columns(bind, table):
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    _add(bind, "emails", sa.Column("list_unsubscribe", sa.Text(), nullable=True))
    _add(bind, "emails", sa.Column("list_unsubscribe_one_click", sa.Boolean(), nullable=False, server_default="0"))
    _add(bind, "emails", sa.Column("list_id", sa.String(length=300), nullable=True))
    _add(bind, "categories", sa.Column("protected", sa.Boolean(), nullable=False, server_default="0"))
    _add(bind, "gmail_accounts", sa.Column("allow_modifications", sa.Boolean(), nullable=False, server_default="0"))
    _add(bind, "cleanup_proposals", sa.Column("sender_key", sa.String(length=400), nullable=True))
    _add(bind, "cleanup_proposals", sa.Column("kind", sa.String(length=32), nullable=False, server_default="promotions"))
    _add(bind, "cleanup_proposals", sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True))
    if "entity_id" not in _columns(bind, "cleanup_proposals"):
        op.execute("ALTER TABLE cleanup_proposals ADD COLUMN entity_id INTEGER REFERENCES entities (id) ON DELETE SET NULL")
    _add(bind, "action_history", sa.Column("batch_id", sa.String(length=36), nullable=True))
    _add(bind, "action_history", sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True))
    if "ix_action_history_batch_id" not in {index["name"] for index in inspect(bind).get_indexes("action_history")}:
        op.create_index("ix_action_history_batch_id", "action_history", ["batch_id"])
    CleanupExclusion.__table__.create(bind=bind, checkfirst=True)
    CleanupRule.__table__.create(bind=bind, checkfirst=True)

    # Keep today's protection: sensitive-sounding categories start protected.
    for category_id, name in bind.execute(text("SELECT id, name FROM categories")).all():
        if any(term in (name or "").casefold() for term in SENSITIVE_TERMS):
            bind.execute(text("UPDATE categories SET protected = 1 WHERE id = :id"), {"id": category_id})
    if get_settings().enable_gmail_modifications:
        bind.execute(text("UPDATE gmail_accounts SET allow_modifications = 1"))


def downgrade() -> None:
    bind = op.get_bind()
    CleanupRule.__table__.drop(bind=bind, checkfirst=True)
    CleanupExclusion.__table__.drop(bind=bind, checkfirst=True)
    if "ix_action_history_batch_id" in {index["name"] for index in inspect(bind).get_indexes("action_history")}:
        op.drop_index("ix_action_history_batch_id", table_name="action_history")
    # entity_id stays: SQLite cannot drop a foreign-key column in place.
    for table, column in (
        ("action_history", "batch_id"), ("action_history", "undone_at"), ("cleanup_proposals", "snoozed_until"), ("cleanup_proposals", "kind"),
        ("cleanup_proposals", "sender_key"), ("gmail_accounts", "allow_modifications"), ("categories", "protected"),
        ("emails", "list_id"), ("emails", "list_unsubscribe_one_click"), ("emails", "list_unsubscribe"),
    ):
        if column in _columns(bind, table):
            op.drop_column(table, column)
