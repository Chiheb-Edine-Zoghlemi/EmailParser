"""Fix the full-text search triggers so emails can be deleted and updated.

The original delete and update triggers used FTS5's 'delete' command, which
only works for contentless tables. On this table it failed with "SQL logic
error", so removing an account, dropping Spam/Trash emails during import, the
end of a full refresh, and edits to an email's text all failed. The triggers
are recreated with plain DELETEs by rowid (see app/database/search_index.py).
"""

from alembic import op
from sqlalchemy import text

from app.database.search_index import install

revision = "0013_fix_search_triggers"
down_revision = "0012_import_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return
    install(lambda sql: bind.execute(text(sql)))
    # Rows whose email is already gone (if any) would only waste space.
    bind.execute(text("DELETE FROM emails_fts WHERE rowid NOT IN (SELECT id FROM emails)"))


def downgrade() -> None:
    # The old triggers were broken; keep the fixed ones.
    pass
