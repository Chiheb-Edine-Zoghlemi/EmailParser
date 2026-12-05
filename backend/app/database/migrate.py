"""Bring the database schema up to date when the backend starts.

This makes a deleted or brand-new database work without running Alembic by
hand: the tables, indexes, search triggers, and starter categories are created
on the next start. Set AUTO_MIGRATE=false to manage migrations yourself.
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from app.core.config import get_settings

logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]


def upgrade_database() -> None:
    settings = get_settings()
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        # SQLite creates the file but not its folder (for example a deleted data/).
        Path(url.database).expanduser().parent.mkdir(parents=True, exist_ok=True)
    # No ini file name: migrations/env.py then leaves the app's logging alone.
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")
    logger.info("Database schema is up to date")
