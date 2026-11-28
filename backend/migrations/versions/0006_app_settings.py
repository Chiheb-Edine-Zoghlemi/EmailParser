"""Add persistent local application settings."""

from alembic import op

from app.models import AppSetting

revision = "0006_app_settings"
down_revision = "0005_flat_categories"
branch_labels = None
depends_on = None


def upgrade() -> None:
    AppSetting.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    AppSetting.__table__.drop(bind=op.get_bind(), checkfirst=True)
