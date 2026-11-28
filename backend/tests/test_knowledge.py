import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models import Category, Email, Entity, KnowledgeCandidate, KnowledgeHistory, ConceptAlias, UserRule
from app.schemas.ai import ConceptResolution, ConceptResolutionBatch
from app.services.intelligence.classification import EmailClassifier
from app.services.knowledge.resolver import ConceptProposal, KnowledgeResolver


class FakeResolverGemini:
    def __init__(self, response):
        self.response = response
        self.prompts = []

    def generate(self, prompt, response_schema):
        self.prompts.append(prompt)
        assert response_schema is ConceptResolutionBatch
        return self.response


class UnexpectedGemini:
    def generate(self, *_args, **_kwargs):
        raise AssertionError("A matching explicit user rule must be applied before Gemini.")


@pytest.fixture
def knowledge_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_semantic_alias_reuses_existing_entity_and_records_alias(knowledge_session):
    db = knowledge_session
    entity = Entity(name="Amazon", normalized_name="amazon", entity_type="company")
    email = Email(gmail_id="knowledge-email", sender_email="orders@amazon.de", content_hash="hash-1")
    db.add_all([entity, email])
    db.flush()
    fake = FakeResolverGemini(
        ConceptResolutionBatch(
            resolutions=[
                ConceptResolution(
                    candidate_name="Amazon.de",
                    concept_type="entity",
                    decision="alias",
                    matched_concept_id=entity.id,
                    canonical_name="Amazon",
                    suggested_alias="Amazon.de",
                    confidence=0.98,
                    reasoning="The sender domain is Amazon's German storefront.",
                    evidence="orders@amazon.de",
                    recommended_action="add_alias",
                )
            ]
        )
    )
    resolver = KnowledgeResolver(gemini=fake)

    outcomes = resolver.resolve_many(db, email, [ConceptProposal("entity", "Amazon.de", 0.95)])
    db.commit()

    assert outcomes[0].concept_id == entity.id
    assert outcomes[0].canonical_name == "Amazon"
    alias = db.scalar(select(ConceptAlias).where(ConceptAlias.alias == "Amazon.de"))
    assert alias is not None
    assert alias.concept_id == entity.id
    assert db.scalar(select(KnowledgeHistory).where(KnowledgeHistory.action == "alias_added")) is not None


def test_high_confidence_new_category_waits_for_user_review(knowledge_session):
    db = knowledge_session
    email = Email(gmail_id="category-email", sender_email="sender@example.test", content_hash="hash-2")
    db.add(email)
    db.flush()
    fake = FakeResolverGemini(
        ConceptResolutionBatch(
            resolutions=[
                ConceptResolution(
                    candidate_name="Travel",
                    concept_type="main_category",
                    decision="new",
                    canonical_name="Travel",
                    confidence=0.99,
                    reasoning="A category should wait for user review.",
                    evidence="The email is travel related.",
                    recommended_action="review",
                )
            ]
        )
    )
    resolver = KnowledgeResolver(gemini=fake)

    outcome = resolver.resolve_many(
        db,
        email,
        [ConceptProposal("main_category", "Travel", 0.98)],
    )[0]
    db.commit()

    assert outcome.decision == "review"
    assert outcome.concept_id is None
    candidate = db.scalar(select(KnowledgeCandidate).where(KnowledgeCandidate.candidate_name == "Travel"))
    assert candidate is not None
    assert candidate.concept_type == "main_category"


def test_user_rule_overrides_ai_and_adds_a_classification(knowledge_session):
    db = knowledge_session
    email = Email(
        gmail_id="rule-email",
        sender_email="alerts@example.test",
        subject="Payment received",
        content_hash="rule-hash",
    )
    rule = UserRule(
        name="Known payment alert",
        conditions={"sender_email": "alerts@example.test"},
        actions={"main_category": "FINANCE", "importance_score": 72},
        priority=1,
    )
    db.add_all([email, rule])
    db.flush()
    classifier = EmailClassifier(gemini=UnexpectedGemini())

    result = classifier.classify(db, email)
    db.commit()

    assert result.main_category == "FINANCE"
    assert result.importance_score == 72
    assert result.ai_model == "user-rule"
    assert email.ai_processed_hash == "rule-hash"
