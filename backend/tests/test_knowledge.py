import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models import Email, UserRule
from app.services.intelligence.classification import EmailClassifier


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
