"""Make Gmail message and thread ids unique per account instead of globally.

Two mailboxes can, in principle, use the same Gmail id. Emails are now unique
on (account_id, gmail_id) and threads gain an account column and are unique on
(account_id, gmail_thread_id). Only indexes change, so the emails table (and
its full-text-search triggers) is not rebuilt.
"""

from alembic import op
from sqlalchemy import inspect, text

revision = "0010_ids_per_account"
down_revision = "0009_accounts_attachments_entities"
branch_labels = None
depends_on = None


def _indexes(bind, table: str) -> dict[str, dict]:
    return {index["name"]: index for index in inspect(bind).get_indexes(table)}


def _make_index(bind, table: str, name: str, columns: list[str], unique: bool) -> None:
    existing = _indexes(bind, table).get(name)
    if existing is not None and bool(existing.get("unique")) == unique:
        return
    if existing is not None:
        op.drop_index(name, table_name=table)
    op.create_index(name, table, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    if "account_id" not in {column["name"] for column in inspect(bind).get_columns("threads")}:
        op.execute("ALTER TABLE threads ADD COLUMN account_id INTEGER REFERENCES gmail_accounts (id) ON DELETE CASCADE")
    bind.execute(text(
        "UPDATE threads SET account_id = (SELECT e.account_id FROM emails e WHERE e.thread_id = threads.id "
        "AND e.account_id IS NOT NULL LIMIT 1) WHERE account_id IS NULL"
    ))
    _make_index(bind, "emails", "ix_emails_gmail_id", ["gmail_id"], unique=False)
    _make_index(bind, "emails", "uq_emails_account_gmail", ["account_id", "gmail_id"], unique=True)
    _make_index(bind, "threads", "ix_threads_gmail_thread_id", ["gmail_thread_id"], unique=False)
    _make_index(bind, "threads", "ix_threads_account_id", ["account_id"], unique=False)
    _make_index(bind, "threads", "uq_threads_account_thread", ["account_id", "gmail_thread_id"], unique=True)


def downgrade() -> None:
    # Restoring global uniqueness would fail if two accounts share an id, so
    # keep the per-account indexes; older code works with them.
    pass
