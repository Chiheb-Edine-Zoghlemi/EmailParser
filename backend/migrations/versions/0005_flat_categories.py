"""Flatten the category taxonomy and retire subcategory records."""

from alembic import op
from sqlalchemy import text

revision = "0005_flat_categories"
down_revision = "0004_incremental_sync_checkpoint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Make the former, more specific category the email's single flat category.
    op.execute(
        "UPDATE classifications SET main_category = substr(subcategory, 1, 80) "
        "WHERE subcategory IS NOT NULL AND trim(subcategory) != '' "
        "AND upper(trim(subcategory)) != 'UNCLASSIFIED'"
    )
    op.execute("UPDATE classifications SET subcategory = NULL")

    # A message previously linked to both a parent and its child should keep
    # only the former child once both concepts become peers in a flat taxonomy.
    op.execute(
        "DELETE FROM email_categories "
        "WHERE category_id IN (SELECT id FROM categories WHERE parent_id IS NULL) "
        "AND EXISTS ("
        "SELECT 1 FROM email_categories child_link "
        "JOIN categories child ON child.id = child_link.category_id "
        "WHERE child_link.email_id = email_categories.email_id "
        "AND child.parent_id = email_categories.category_id)"
    )
    op.execute("UPDATE knowledge_candidates SET concept_type = 'main_category' WHERE concept_type = 'subcategory'")
    op.execute("UPDATE knowledge_history SET concept_type = 'main_category' WHERE concept_type = 'subcategory'")
    op.execute("UPDATE knowledge_feedback SET correction_type = 'main_category' WHERE correction_type = 'subcategory'")
    op.execute("UPDATE knowledge_relationships SET source_concept_type = 'main_category' WHERE source_concept_type = 'subcategory'")
    op.execute("UPDATE knowledge_relationships SET target_concept_type = 'main_category' WHERE target_concept_type = 'subcategory'")
    op.execute("UPDATE concept_aliases SET concept_type = 'main_category' WHERE concept_type = 'subcategory'")
    op.execute("UPDATE knowledge_candidates SET parent_concept_id = NULL WHERE concept_type = 'main_category'")

    # The old hierarchy allowed the same category name under several parents.
    # Merge those rows now that the normalized name is global.
    bind = op.get_bind()
    categories = bind.execute(
        text("SELECT id, name, normalized_name FROM categories ORDER BY id")
    ).all()
    keepers: dict[str, tuple[int, str]] = {}
    for category_id, name, normalized_name in categories:
        keeper = keepers.get(normalized_name)
        if keeper is None:
            keepers[normalized_name] = (category_id, name)
            continue
        keeper_id, keeper_name = keeper
        links = bind.execute(
            text("SELECT email_id, confidence, source FROM email_categories WHERE category_id = :id"),
            {"id": category_id},
        ).all()
        for email_id, confidence, source in links:
            already_linked = bind.execute(
                text("SELECT 1 FROM email_categories WHERE email_id = :email AND category_id = :category"),
                {"email": email_id, "category": keeper_id},
            ).first()
            if already_linked is None:
                bind.execute(
                    text(
                        "INSERT INTO email_categories (email_id, category_id, confidence, source) "
                        "VALUES (:email, :category, :confidence, :source)"
                    ),
                    {"email": email_id, "category": keeper_id, "confidence": confidence, "source": source},
                )
        bind.execute(text("DELETE FROM email_categories WHERE category_id = :id"), {"id": category_id})
        bind.execute(
            text("UPDATE classifications SET main_category = :new WHERE main_category = :old"),
            {"new": keeper_name, "old": name},
        )
        aliases = bind.execute(
            text("SELECT alias, language, confidence, source FROM concept_aliases WHERE concept_type = 'main_category' AND concept_id = :id"),
            {"id": category_id},
        ).all()
        for alias, language, confidence, source in aliases:
            exists = bind.execute(
                text(
                    "SELECT 1 FROM concept_aliases WHERE concept_type = 'main_category' "
                    "AND concept_id = :id AND alias = :alias"
                ),
                {"id": keeper_id, "alias": alias},
            ).first()
            if exists is None:
                bind.execute(
                    text(
                        "INSERT INTO concept_aliases "
                        "(concept_type, concept_id, alias, language, confidence, source) "
                        "VALUES ('main_category', :id, :alias, :language, :confidence, :source)"
                    ),
                    {"id": keeper_id, "alias": alias, "language": language, "confidence": confidence, "source": source},
                )
        bind.execute(
            text("DELETE FROM concept_aliases WHERE concept_type = 'main_category' AND concept_id = :id"),
            {"id": category_id},
        )
        bind.execute(
            text("UPDATE knowledge_history SET concept_id = :new WHERE concept_type = 'main_category' AND concept_id = :old"),
            {"new": keeper_id, "old": category_id},
        )
        bind.execute(
            text("UPDATE knowledge_relationships SET source_concept_id = :new WHERE source_concept_type = 'main_category' AND source_concept_id = :old"),
            {"new": keeper_id, "old": category_id},
        )
        bind.execute(
            text("UPDATE knowledge_relationships SET target_concept_id = :new WHERE target_concept_type = 'main_category' AND target_concept_id = :old"),
            {"new": keeper_id, "old": category_id},
        )
        bind.execute(
            text("UPDATE knowledge_candidates SET proposed_match_id = :new WHERE concept_type = 'main_category' AND proposed_match_id = :old"),
            {"new": keeper_id, "old": category_id},
        )
        bind.execute(text("DELETE FROM categories WHERE id = :id"), {"id": category_id})

    # Merge duplicate names before clearing parent_id. The existing unique
    # constraint is scoped to (parent_id, normalized_name), so flattening first
    # would conflict when the same category name exists under different parents.
    op.execute("UPDATE categories SET parent_id = NULL, category_type = 'main'")


def downgrade() -> None:
    # The original parent relationships and category distinction cannot be
    # reconstructed after the flat model has been applied.
    pass
