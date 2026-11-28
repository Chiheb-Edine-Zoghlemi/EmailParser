The initial migration creates the SQLAlchemy schema and the SQLite FTS5 table with
insert, update, and delete triggers. Later schema changes should be added as new,
reviewed Alembic revisions. Do not edit an initial revision after it has been used
to initialize a personal database.
