"""Remember the outcome of each account's latest import (result or error)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0012_import_status"
down_revision = "0011_cleanup_redesign"
branch_labels = None
depends_on = None

COLUMNS = (
    ("last_attempt_at", sa.DateTime(timezone=True)),
    ("last_result", sa.Text()),
    ("last_error", sa.Text()),
)


def upgrade() -> None:
    existing = {column["name"] for column in inspect(op.get_bind()).get_columns("sync_state")}
    for name, column_type in COLUMNS:
        if name not in existing:
            op.add_column("sync_state", sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    existing = {column["name"] for column in inspect(op.get_bind()).get_columns("sync_state")}
    for name, _ in reversed(COLUMNS):
        if name in existing:
            op.drop_column("sync_state", name)
