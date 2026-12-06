"""SQLite full-text search (FTS5) index for emails and the triggers that keep it in sync.

``emails_fts`` is a regular FTS5 table (it stores its own copy of the text), so
rows are removed with a plain DELETE by rowid. The special
``INSERT INTO emails_fts(emails_fts, ...) VALUES('delete', ...)`` command only
works for contentless or external-content tables; on this table it fails with
"SQL logic error", which used to break every email delete and text update.
"""

CREATE_TABLE = "CREATE VIRTUAL TABLE IF NOT EXISTS emails_fts USING fts5(subject, sender, body_text, snippet)"

TRIGGERS = {
    "emails_fts_insert": (
        "CREATE TRIGGER emails_fts_insert AFTER INSERT ON emails BEGIN "
        "INSERT INTO emails_fts(rowid, subject, sender, body_text, snippet) "
        "VALUES (new.id, new.subject, new.sender_email, new.body_text, new.snippet); END"
    ),
    "emails_fts_delete": (
        "CREATE TRIGGER emails_fts_delete AFTER DELETE ON emails BEGIN "
        "DELETE FROM emails_fts WHERE rowid = old.id; END"
    ),
    "emails_fts_update": (
        "CREATE TRIGGER emails_fts_update AFTER UPDATE OF subject, sender_email, body_text, snippet ON emails BEGIN "
        "DELETE FROM emails_fts WHERE rowid = old.id; "
        "INSERT INTO emails_fts(rowid, subject, sender, body_text, snippet) "
        "VALUES (new.id, new.subject, new.sender_email, new.body_text, new.snippet); END"
    ),
}


def install(execute) -> None:
    """(Re)create the index table and triggers. ``execute`` runs one SQL string."""
    execute(CREATE_TABLE)
    for name, sql in TRIGGERS.items():
        execute(f"DROP TRIGGER IF EXISTS {name}")
        execute(sql)
