"""Store HTML message bodies for Gmail-like email rendering."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0003_email_html_body"
down_revision = "0002_taxonomy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("emails")}
    if "body_html" not in columns:
        op.add_column(
            "emails",
            sa.Column("body_html", sa.Text(), nullable=False, server_default=""),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("emails")}
    if "body_html" in columns:
        op.drop_column("emails", "body_html")
