"""Seed the configurable starter taxonomy and document types."""

from alembic import op
from sqlalchemy.orm import Session

from app.services.knowledge.taxonomy import seed_default_taxonomy

revision = "0002_taxonomy"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with Session(bind=op.get_bind()) as session:
        seed_default_taxonomy(session)
        session.commit()


def downgrade() -> None:
    # Keep taxonomy values if a user has already classified or edited them.
    pass
