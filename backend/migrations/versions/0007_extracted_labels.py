"""Store raw AI labels per email so the Knowledge Center can organize them.

Adds:
- ``extracted_labels``: the category, document type, and keywords exactly as
  the AI extracted them from each email's latest analysis.
- ``user_defined`` on categories, keywords, and document types, so AI
  organization keeps concepts the user created or edited.
- ``classifications.summary`` for the per-email summary.

Existing analyses are copied into ``extracted_labels`` so organization works
without analyzing the archive again. Pending review candidates for categories,
keywords, and document types are superseded: unassigned raw labels now play
that role.
"""

import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

from app.models import ExtractedLabel

revision = "0007_extracted_labels"
down_revision = "0006_app_settings"
branch_labels = None
depends_on = None

CONCEPT_TABLES = {
    "main_category": "categories",
    "keyword": "keywords",
    "document_type": "document_types",
}
USER_ACTIONS = ("created_by_user", "renamed_by_user", "created_by_user_review", "created_by_user_rule")


def _normalize(value: str) -> str:
    # Same rule as app.services.knowledge.resolver.normalize_concept, copied so
    # this migration keeps working if that function changes later.
    value = value.casefold().strip().replace("_", " ")
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))


def _columns(bind, table: str) -> set[str]:
    return {column["name"] for column in inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    ExtractedLabel.__table__.create(bind=bind, checkfirst=True)

    for table in CONCEPT_TABLES.values():
        if "user_defined" not in _columns(bind, table):
            op.add_column(table, sa.Column("user_defined", sa.Boolean(), nullable=False, server_default="0"))
    if "summary" not in _columns(bind, "classifications"):
        op.add_column("classifications", sa.Column("summary", sa.Text(), nullable=True))

    already_backfilled = bind.execute(text("SELECT 1 FROM extracted_labels LIMIT 1")).first()
    if already_backfilled is None:
        rows: list[dict] = []
        latest = bind.execute(text(
            "SELECT c.email_id, c.main_category, c.document_type FROM classifications c "
            "JOIN (SELECT email_id, MAX(id) AS latest_id FROM classifications GROUP BY email_id) l "
            "ON l.latest_id = c.id"
        )).all()
        for email_id, main_category, document_type in latest:
            for label_type, value in (("main_category", main_category), ("document_type", document_type)):
                if value and _normalize(value):
                    rows.append({"email_id": email_id, "label_type": label_type, "name": value[:220], "normalized_name": _normalize(value)[:240]})
        keyword_links = bind.execute(text(
            "SELECT ek.email_id, k.keyword FROM email_keywords ek JOIN keywords k ON k.id = ek.keyword_id"
        )).all()
        for email_id, keyword in keyword_links:
            if keyword and _normalize(keyword):
                rows.append({"email_id": email_id, "label_type": "keyword", "name": keyword[:220], "normalized_name": _normalize(keyword)[:240]})
        if rows:
            bind.execute(
                text(
                    "INSERT INTO extracted_labels (email_id, label_type, name, normalized_name) "
                    "VALUES (:email_id, :label_type, :name, :normalized_name)"
                ),
                rows,
            )

    placeholders = ", ".join(f"'{action}'" for action in USER_ACTIONS)
    for concept_type, table in CONCEPT_TABLES.items():
        bind.execute(text(
            f"UPDATE {table} SET user_defined = 1 WHERE id IN ("
            f"SELECT concept_id FROM knowledge_history WHERE concept_type = '{concept_type}' "
            f"AND action IN ({placeholders}))"
        ))

    bind.execute(text(
        "UPDATE knowledge_candidates SET status = 'superseded' "
        "WHERE status = 'pending_review' AND concept_type IN ('main_category', 'keyword', 'document_type')"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    if "summary" in _columns(bind, "classifications"):
        op.drop_column("classifications", "summary")
    for table in CONCEPT_TABLES.values():
        if "user_defined" in _columns(bind, table):
            op.drop_column(table, "user_defined")
    ExtractedLabel.__table__.drop(bind=bind, checkfirst=True)
