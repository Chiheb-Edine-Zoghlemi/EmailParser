"""Persist Gmail History API pagination checkpoints."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0004_incremental_sync_checkpoint"
down_revision = "0003_email_html_body"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("sync_state")}
    additions = (
        ("incremental_sync_start_history_id", sa.String(length=100)),
        ("incremental_sync_page_token", sa.Text()),
        ("incremental_sync_latest_history_id", sa.String(length=100)),
    )
    for name, column_type in additions:
        if name not in columns:
            op.add_column("sync_state", sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("sync_state")}
    for name in (
        "incremental_sync_latest_history_id",
        "incremental_sync_page_token",
        "incremental_sync_start_history_id",
    ):
        if name in columns:
            op.drop_column("sync_state", name)
