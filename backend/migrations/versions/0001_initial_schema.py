"""Create the initial MailPilot local intelligence schema."""

from alembic import op

from app import models  # noqa: F401 - register all mapped tables before create_all
from app.database.base import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "sqlite":
        op.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS emails_fts USING fts5("
            "subject, sender, body_text, snippet)"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS emails_fts_insert AFTER INSERT ON emails BEGIN "
            "INSERT INTO emails_fts(rowid, subject, sender, body_text, snippet) "
            "VALUES (new.id, new.subject, new.sender_email, new.body_text, new.snippet); END"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS emails_fts_delete AFTER DELETE ON emails BEGIN "
            "INSERT INTO emails_fts(emails_fts, rowid, subject, sender, body_text, snippet) "
            "VALUES ('delete', old.id, old.subject, old.sender_email, old.body_text, old.snippet); END"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS emails_fts_update AFTER UPDATE OF subject, sender_email, body_text, snippet "
            "ON emails BEGIN "
            "INSERT INTO emails_fts(emails_fts, rowid, subject, sender, body_text, snippet) "
            "VALUES ('delete', old.id, old.subject, old.sender_email, old.body_text, old.snippet); "
            "INSERT INTO emails_fts(rowid, subject, sender, body_text, snippet) "
            "VALUES (new.id, new.subject, new.sender_email, new.body_text, new.snippet); END"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS emails_fts_insert")
        op.execute("DROP TRIGGER IF EXISTS emails_fts_delete")
        op.execute("DROP TRIGGER IF EXISTS emails_fts_update")
        op.execute("DROP TABLE IF EXISTS emails_fts")
    Base.metadata.drop_all(bind=bind)
