"""Give every Gmail account its own knowledge, plus rejected labels and trash tracking.

Categories, keywords, document types, entities, and their aliases used to be
shared by all accounts, so one mailbox's emails linked to concepts another
mailbox's emails had created. Each now belongs to one account:

- A concept used by emails of several accounts is kept for the first of them
  (lowest account id) and copied for each other one; that account's email
  links, aliases, and cleanup groups move to its copy (entity recaps are
  rewritten per account). A concept no email uses goes to the first account,
  and every account gets the starter categories and document types it lacks.
  Names are unique per account instead of globally.
- ``rejected_labels`` holds labels dismissed from New discoveries.
- ``emails.is_trashed`` marks emails Cleanup moved to the trash, so a later
  import keeps them (with their analysis) for Undo.

Emails without an account keep concepts without an account.
"""

from alembic import op
from sqlalchemy import inspect, text

from app.models import RejectedLabel
from app.services.knowledge.taxonomy import DEFAULT_CATEGORIES, DEFAULT_DOCUMENT_TYPES

revision = "0014_knowledge_per_account"
down_revision = "0013_fix_search_triggers"
branch_labels = None
depends_on = None

# concept type -> (table, normalized column, link table, link column or None)
CONCEPTS = {
    "main_category": ("categories", "normalized_name", "email_categories", "category_id"),
    "keyword": ("keywords", "normalized_keyword", "email_keywords", "keyword_id"),
    "entity": ("entities", "normalized_name", "email_entities", "entity_id"),
    # Emails point at document types by name (on the analysis), not by link.
    "document_type": ("document_types", "normalized_name", None, None),
}
# Old global unique indexes, by table (SQLite names them after the column).
OLD_UNIQUE = {
    "keywords": ["ix_keywords_normalized_keyword"],
    "entities": ["ix_entities_normalized_name"],
    "document_types": ["ix_document_types_normalized_name"],
}
NEW_UNIQUE = {
    "categories": ("uq_categories_account_name", "normalized_name"),
    "keywords": ("uq_keywords_account_name", "normalized_keyword"),
    "entities": ("uq_entities_account_name", "normalized_name"),
    "document_types": ("uq_document_types_account_name", "normalized_name"),
}


def _columns(bind, table: str) -> dict[str, dict]:
    return {column["name"]: column for column in inspect(bind).get_columns(table)}


def _indexes(bind, table: str) -> dict[str, dict]:
    return {index["name"]: index for index in inspect(bind).get_indexes(table)}


def _add_account_column(bind, table: str) -> None:
    if "account_id" not in _columns(bind, table):
        # Plain SQL: SQLite accepts a foreign key on ADD COLUMN when the default
        # is NULL, and batch mode would rebuild the table.
        op.execute(f"ALTER TABLE {table} ADD COLUMN account_id INTEGER REFERENCES gmail_accounts (id) ON DELETE CASCADE")
    if f"ix_{table}_account_id" not in _indexes(bind, table):
        op.create_index(f"ix_{table}_account_id", table, ["account_id"])


def _rebuild_without_inline_unique(bind, table: str) -> None:
    """Drop a UNIQUE written inside CREATE TABLE (SQLite cannot drop it in place).

    Only ``categories`` has one (``parent_id, normalized_name``) in older
    databases; batch mode copies the table without it.
    """
    constraints = inspect(bind).get_unique_constraints(table)
    if not constraints:
        return
    with op.batch_alter_table(table, recreate="always") as batch:
        for constraint in constraints:
            if constraint.get("name"):
                batch.drop_constraint(constraint["name"], type_="unique")


def _copy_row(bind, table: str, row: dict, account_id: int) -> int:
    values = {key: value for key, value in row.items() if key != "id"}
    values["account_id"] = account_id
    columns = ", ".join(values)
    placeholders = ", ".join(f":{key}" for key in values)
    result = bind.execute(text(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"), values)
    return int(result.lastrowid)


def _accounts_using(bind, link_table: str | None, link_column: str | None, concept_type: str, concept_id: int, key: str) -> list[int]:
    if link_table:
        query = (
            f"SELECT DISTINCT e.account_id FROM {link_table} l JOIN emails e ON e.id = l.email_id "
            f"WHERE l.{link_column} = :id AND e.account_id IS NOT NULL ORDER BY e.account_id"
        )
        return [row[0] for row in bind.execute(text(query), {"id": concept_id})]
    # Document types have no link table: use the emails' raw labels (the name
    # or one of its aliases) and their analyses.
    keys = {key, *(
        " ".join(str(alias).casefold().replace("_", " ").split())
        for (alias,) in bind.execute(text(
            "SELECT alias FROM concept_aliases WHERE concept_type = :type AND concept_id = :id"
        ), {"type": concept_type, "id": concept_id})
    )}
    accounts: set[int] = set()
    for value in keys:
        accounts.update(row[0] for row in bind.execute(text(
            "SELECT DISTINCT e.account_id FROM extracted_labels l JOIN emails e ON e.id = l.email_id "
            "WHERE l.label_type = 'document_type' AND l.normalized_name = :key AND e.account_id IS NOT NULL"
        ), {"key": value}))
    accounts.update(row[0] for row in bind.execute(text(
        "SELECT DISTINCT e.account_id FROM classifications c JOIN emails e ON e.id = c.email_id "
        "WHERE lower(trim(replace(c.document_type, '_', ' '))) = :key AND e.account_id IS NOT NULL"
    ), {"key": key}))
    return sorted(accounts)


def _split(bind, concept_type: str, first_account: int | None) -> None:
    table, key_column, link_table, link_column = CONCEPTS[concept_type]
    rows = [dict(row._mapping) for row in bind.execute(text(f"SELECT * FROM {table} WHERE account_id IS NULL ORDER BY id"))]
    for row in rows:
        concept_id = row["id"]
        accounts = _accounts_using(bind, link_table, link_column, concept_type, concept_id, row[key_column])
        if not accounts:
            if first_account is not None:
                bind.execute(text(f"UPDATE {table} SET account_id = :account WHERE id = :id"), {"account": first_account, "id": concept_id})
                bind.execute(text(
                    "UPDATE concept_aliases SET account_id = :account WHERE concept_type = :type AND concept_id = :id"
                ), {"account": first_account, "type": concept_type, "id": concept_id})
            continue
        owner, others = accounts[0], accounts[1:]
        bind.execute(text(f"UPDATE {table} SET account_id = :account WHERE id = :id"), {"account": owner, "id": concept_id})
        aliases = [dict(alias._mapping) for alias in bind.execute(text(
            "SELECT * FROM concept_aliases WHERE concept_type = :type AND concept_id = :id"
        ), {"type": concept_type, "id": concept_id})]
        bind.execute(text(
            "UPDATE concept_aliases SET account_id = :account WHERE concept_type = :type AND concept_id = :id"
        ), {"account": owner, "type": concept_type, "id": concept_id})
        for account in others:
            copy_id = _copy_row(bind, table, row, account)
            if link_table:
                bind.execute(text(
                    f"UPDATE {link_table} SET {link_column} = :copy WHERE {link_column} = :id "
                    f"AND email_id IN (SELECT id FROM emails WHERE account_id = :account)"
                ), {"copy": copy_id, "id": concept_id, "account": account})
            for alias in aliases:
                values = {key: value for key, value in alias.items() if key != "id"}
                values.update(concept_id=copy_id, account_id=account)
                columns = ", ".join(values)
                bind.execute(text(f"INSERT INTO concept_aliases ({columns}) VALUES ({', '.join(':' + key for key in values)})"), values)
            if concept_type == "entity":
                bind.execute(text(
                    "UPDATE cleanup_proposals SET entity_id = :copy WHERE entity_id = :id AND account_id = :account"
                ), {"copy": copy_id, "id": concept_id, "account": account})
                bind.execute(text(
                    "UPDATE cleanup_proposals SET sender_key = :new WHERE sender_key = :old AND account_id = :account"
                ), {"new": f"entity:{copy_id}", "old": f"entity:{concept_id}", "account": account})
                for rule_table in ("cleanup_rules", "cleanup_exclusions"):
                    bind.execute(text(
                        f"UPDATE {rule_table} SET sender_key = :new WHERE sender_key = :old AND account_id = :account"
                    ), {"new": f"entity:{copy_id}", "old": f"entity:{concept_id}", "account": account})
                # The recap described every account's emails; the copy writes its own.
                bind.execute(text(
                    "UPDATE entities SET recap = NULL, recap_reasons = NULL, recap_email_count = NULL, recap_generated_at = NULL "
                    "WHERE id IN (:id, :copy)"
                ), {"id": concept_id, "copy": copy_id})


def _merge_duplicates(bind, concept_type: str) -> None:
    """Keep one row per (account, name), e.g. a retired sub-category sharing a main one's name."""
    table, key_column, link_table, link_column = CONCEPTS[concept_type]
    groups = bind.execute(text(
        f"SELECT account_id, {key_column}, MIN(id) FROM {table} GROUP BY account_id, {key_column} HAVING COUNT(*) > 1"
    )).all()
    for account_id, key, keeper in groups:
        account_filter = "account_id IS NULL" if account_id is None else "account_id = :account"
        duplicates = [row[0] for row in bind.execute(text(
            f"SELECT id FROM {table} WHERE {account_filter} AND {key_column} = :key AND id != :keeper"
        ), {"account": account_id, "key": key, "keeper": keeper})]
        for duplicate in duplicates:
            params = {"keeper": keeper, "duplicate": duplicate, "type": concept_type}
            if link_table:
                bind.execute(text(
                    f"UPDATE OR IGNORE {link_table} SET {link_column} = :keeper WHERE {link_column} = :duplicate"
                ), params)
                bind.execute(text(f"DELETE FROM {link_table} WHERE {link_column} = :duplicate"), params)
            bind.execute(text(
                "UPDATE OR IGNORE concept_aliases SET concept_id = :keeper WHERE concept_type = :type AND concept_id = :duplicate"
            ), params)
            bind.execute(text("DELETE FROM concept_aliases WHERE concept_type = :type AND concept_id = :duplicate"), params)
            if concept_type == "main_category":
                bind.execute(text("UPDATE categories SET parent_id = NULL WHERE parent_id = :duplicate"), params)
            if concept_type == "entity":
                bind.execute(text("UPDATE cleanup_proposals SET entity_id = :keeper WHERE entity_id = :duplicate"), params)
            bind.execute(text(f"DELETE FROM {table} WHERE id = :duplicate"), params)


def _seed(bind, account_id: int) -> None:
    """Give an account the starter categories and document types it lacks."""
    for name in DEFAULT_CATEGORIES:
        display, key = name.replace("_", " ").title(), " ".join(name.casefold().replace("_", " ").split())
        if bind.execute(text("SELECT 1 FROM categories WHERE account_id = :account AND normalized_name = :key"),
                        {"account": account_id, "key": key}).first() is None:
            bind.execute(text(
                "INSERT INTO categories (account_id, name, normalized_name, description, category_type, status, user_defined, protected, created_at) "
                "VALUES (:account, :name, :key, :description, 'main', 'active', 0, 0, CURRENT_TIMESTAMP)"
            ), {"account": account_id, "name": display, "key": key, "description": f"{display} email"})
    for name in DEFAULT_DOCUMENT_TYPES:
        display, key = name.replace("_", " ").title(), " ".join(name.casefold().replace("_", " ").split())
        if bind.execute(text("SELECT 1 FROM document_types WHERE account_id = :account AND normalized_name = :key"),
                        {"account": account_id, "key": key}).first() is None:
            bind.execute(text(
                "INSERT INTO document_types (account_id, name, normalized_name, user_defined, created_at) "
                "VALUES (:account, :name, :key, 0, CURRENT_TIMESTAMP)"
            ), {"account": account_id, "name": display, "key": key})


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    if "is_trashed" not in _columns(bind, "emails"):
        op.execute("ALTER TABLE emails ADD COLUMN is_trashed BOOLEAN NOT NULL DEFAULT 0")
    if "ix_emails_is_trashed" not in _indexes(bind, "emails"):
        op.create_index("ix_emails_is_trashed", "emails", ["is_trashed"])
    RejectedLabel.__table__.create(bind=bind, checkfirst=True)
    # Imports drop trashed emails, so one still here with TRASH was trashed by Cleanup.
    bind.execute(text("UPDATE emails SET is_trashed = 1 WHERE gmail_labels LIKE '%\"TRASH\"%'"))

    if is_sqlite:
        _rebuild_without_inline_unique(bind, "categories")
    else:
        for constraint in inspect(bind).get_unique_constraints("categories"):
            if constraint.get("name"):
                op.drop_constraint(constraint["name"], "categories", type_="unique")
    for table, names in OLD_UNIQUE.items():
        existing = _indexes(bind, table)
        for name in names:
            if name in existing and existing[name].get("unique"):
                op.drop_index(name, table_name=table)
                column = existing[name]["column_names"][0]
                op.create_index(name, table, [column], unique=False)
    for table in ("categories", "keywords", "document_types", "entities", "concept_aliases"):
        _add_account_column(bind, table)

    first = bind.execute(text("SELECT MIN(id) FROM gmail_accounts")).scalar()
    for concept_type in CONCEPTS:
        _split(bind, concept_type, first)
    if first is None:
        # No account yet: the starter list is seeded when one is connected.
        bind.execute(text(
            "DELETE FROM categories WHERE account_id IS NULL AND user_defined = 0 "
            "AND id NOT IN (SELECT category_id FROM email_categories)"
        ))
        bind.execute(text(
            "DELETE FROM document_types WHERE account_id IS NULL AND user_defined = 0 "
            "AND normalized_name NOT IN (SELECT normalized_name FROM extracted_labels WHERE label_type = 'document_type')"
        ))
    for (account_id,) in bind.execute(text("SELECT id FROM gmail_accounts ORDER BY id")).all():
        _seed(bind, account_id)
    for concept_type in CONCEPTS:
        _merge_duplicates(bind, concept_type)
    # Aliases of concepts that no longer exist would only mislead.
    bind.execute(text("DELETE FROM concept_aliases WHERE account_id IS NULL AND concept_id NOT IN ("
                      "SELECT id FROM categories UNION SELECT id FROM keywords UNION SELECT id FROM document_types "
                      "UNION SELECT id FROM entities)"))

    for table, (name, column) in NEW_UNIQUE.items():
        if name not in _indexes(bind, table):
            op.create_index(name, table, ["account_id", column], unique=True)


def downgrade() -> None:
    # Splitting concepts per account cannot be undone without merging the
    # user's per-account edits; older code ignores the account columns.
    bind = op.get_bind()
    for table, (name, _column) in NEW_UNIQUE.items():
        if name in _indexes(bind, table):
            op.drop_index(name, table_name=table)
