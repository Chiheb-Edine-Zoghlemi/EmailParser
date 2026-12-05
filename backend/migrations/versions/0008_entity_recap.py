"""Save an AI recap per entity: why the user receives these emails."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0008_entity_recap"
down_revision = "0007_extracted_labels"
branch_labels = None
depends_on = None

COLUMNS = (
    ("recap", sa.Text()),
    ("recap_reasons", sa.JSON()),
    ("recap_email_count", sa.Integer()),
    ("recap_generated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    existing = {column["name"] for column in inspect(op.get_bind()).get_columns("entities")}
    for name, column_type in COLUMNS:
        if name not in existing:
            op.add_column("entities", sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    existing = {column["name"] for column in inspect(op.get_bind()).get_columns("entities")}
    for name, _ in reversed(COLUMNS):
        if name in existing:
            op.drop_column("entities", name)
