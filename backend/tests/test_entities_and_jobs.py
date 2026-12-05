"""Entity profiles and recaps, sender roles, and pausing import or analysis."""

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.routes import entities as entities_routes
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models import Attachment, Classification, Email, Entity, Keyword, ProcessingJob, SyncState
from app.models.models import email_entities
from app.schemas.ai import (
    BatchEmailExtraction,
    EmailExtraction,
    EmailExtractionBatch,
    EntityRecap,
    EntityRelationshipReason,
    ExtractedEntity,
)
from app.services import jobs as jobs_module
from app.services.gmail import sync as sync_module
from app.services.intelligence import classification as classification_module
from app.services.intelligence.classification import EmailClassifier
from app.services.jobs import JobPaused, job_runner
from app.services.knowledge import entity_recap as recap_module


def _seed(callback):
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        result = callback(db)
        db.commit()
        return result
    finally:
        generator.close()


def _linked_email(db, entity, subject, *, sender, category, document_type=None, attachments=(), sent_by=False,
                  keywords=(), importance=10):
    email = Email(gmail_id=subject, sender_email=sender, subject=subject, has_attachments=bool(attachments), content_hash=subject)
    email.classifications.append(Classification(
        main_category=category, document_type=document_type, importance_score=importance, urgency_score=0,
        summary=f"Summary of {subject}",
    ))
    for name in attachments:
        email.attachments.append(Attachment(filename=name))
    for keyword in keywords:
        email.keywords.append(keyword)
    db.add(email)
    db.flush()
    db.execute(email_entities.insert().values(email_id=email.id, entity_id=entity.id, is_primary=sent_by))
    return email


def test_entity_profile_lists_senders_categories_documents_and_keywords(client):
    def seed(db):
        netflix = Entity(name="Netflix", normalized_name="netflix", entity_type="service")
        db.add(netflix)
        db.flush()
        billing = Keyword(keyword="billing", normalized_keyword="billing")
        _linked_email(db, netflix, "Your receipt", sender="info@netflix.com", category="Finance",
                      document_type="Receipt", attachments=["receipt.pdf"], sent_by=True, keywords=[billing])
        _linked_email(db, netflix, "New shows", sender="info@netflix.com", category="Entertainment", sent_by=True)
        _linked_email(db, netflix, "Card charged by Netflix", sender="alerts@bank.test", category="Finance",
                      document_type="Payment Confirmation", keywords=[billing])
        return netflix.id

    entity_id = _seed(seed)
    detail = client.get(f"/api/v1/entities/{entity_id}").json()

    assert detail["email_count"] == 3 and detail["sender_count"] == 2
    assert [(item["email"], item["email_count"], item["sends_as_entity"]) for item in detail["senders"]] == [
        ("info@netflix.com", 2, True), ("alerts@bank.test", 1, False),
    ]
    assert detail["categories"] == [{"name": "Finance", "email_count": 2}, {"name": "Entertainment", "email_count": 1}]
    # Documents only count emails with attachments.
    assert detail["document_types"] == [{"name": "Receipt", "email_count": 1}]
    assert detail["documents"][0]["attachments"] == ["receipt.pdf"]
    assert detail["keywords"] == [{"name": "billing", "email_count": 2}]
    assert detail["recap"] is None
    assert client.get("/api/v1/entities").json()["items"][0]["sender_count"] == 2


class RecapGemini:
    def __init__(self):
        self.prompts = []

    def generate(self, prompt, schema, **_kwargs):
        assert schema is EntityRecap
        self.prompts.append(prompt)
        return EntityRecap(
            summary="You have a Netflix subscription and receive monthly receipts.",
            reasons=[EntityRelationshipReason(kind="subscription", detail="Premium plan, EUR 17.99 per month")],
        )


def test_entity_recap_is_saved_and_marked_stale_after_new_email(client, monkeypatch):
    gemini = RecapGemini()
    monkeypatch.setattr(recap_module, "GeminiClient", lambda: gemini)
    monkeypatch.setattr(entities_routes, "get_settings", lambda: SimpleNamespace(gemini_api_key="key", gemini_model="model"))

    def seed(db):
        netflix = Entity(name="Netflix", normalized_name="netflix", entity_type="service")
        db.add(netflix)
        db.flush()
        _linked_email(db, netflix, "Your receipt", sender="info@netflix.com", category="Finance", sent_by=True)
        return netflix.id

    entity_id = _seed(seed)
    response = client.post(f"/api/v1/entities/{entity_id}/recap")
    assert response.status_code == 200
    assert response.json()["reasons"] == [{"kind": "subscription", "detail": "Premium plan, EUR 17.99 per month"}]
    assert "Summary of Your receipt" in gemini.prompts[0]

    recap = client.get(f"/api/v1/entities/{entity_id}").json()["recap"]
    assert recap["summary"].startswith("You have a Netflix subscription")
    assert recap["stale"] is False

    def add_email(db):
        _linked_email(db, db.get(Entity, entity_id), "Price change", sender="info@netflix.com", category="Finance")

    _seed(add_email)
    assert client.get(f"/api/v1/entities/{entity_id}").json()["recap"]["stale"] is True


def test_recap_needs_gemini(client, monkeypatch):
    monkeypatch.setattr(entities_routes, "get_settings", lambda: SimpleNamespace(gemini_api_key=None, gemini_model=None))
    entity_id = _seed(lambda db: (db.add(Entity(name="X", normalized_name="x")), db.flush(), db.scalar(select(Entity.id)))[2])
    assert client.post(f"/api/v1/entities/{entity_id}/recap").status_code == 409


def test_senders_explorer_is_gone(client):
    assert client.get("/api/v1/explorers/senders").status_code == 422


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


class ExtractionGemini:
    def __init__(self, entities):
        self.entities = entities

    def generate(self, _prompt, _schema, **_kwargs):
        return EmailExtractionBatch(results=[BatchEmailExtraction(email_id=self.email_id, extraction=EmailExtraction(
            main_category="Travel", summary="Booking confirmed.", keywords=[], entities=self.entities,
            importance_score=50, urgency_score=10, confidence=0.9, requires_action=False, requires_reply=False,
            reasoning="Test.", recommendation="Keep it.",
        ))])


class EntityResolver:
    """Links every proposed entity to an existing entity of the same name."""

    def resolve_many_batch(self, db, requests):
        from app.services.knowledge.resolver import ResolutionOutcome
        outcomes = {}
        for email, proposals in requests:
            outcomes[email.id] = [
                ResolutionOutcome("entity", p.name, p.name, db.scalar(select(Entity.id).where(Entity.name == p.name)), 1.0, "existing")
                for p in proposals
            ]
        return outcomes


def test_analysis_marks_the_sending_entity(session_factory):
    with session_factory() as db:
        db.add_all([
            Entity(name="Booking.com", normalized_name="booking com"),
            Entity(name="Hotel Avenida", normalized_name="hotel avenida"),
        ])
        email = Email(gmail_id="b1", sender_email="noreply@booking.com", subject="Your stay", content_hash="b1")
        db.add(email)
        db.flush()
        gemini = ExtractionGemini([
            ExtractedEntity(name="Booking.com", entity_type="company", role="sender", confidence=0.9),
            ExtractedEntity(name="Hotel Avenida", entity_type="organization", role="mentioned", confidence=0.9),
        ])
        gemini.email_id = email.id
        EmailClassifier(gemini=gemini, resolver=EntityResolver()).classify(db, email)
        db.commit()

        roles = {
            name: primary
            for name, primary in db.execute(
                select(Entity.name, email_entities.c.is_primary).join(email_entities, email_entities.c.entity_id == Entity.id)
            )
        }
        assert roles == {"Booking.com": True, "Hotel Avenida": False}


def test_paused_analysis_stops_before_the_next_batch(session_factory, monkeypatch):
    monkeypatch.setattr(classification_module, "SessionLocal", session_factory)
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **_kwargs: None)
    with session_factory() as db:
        db.add(Email(gmail_id="p1", sender_email="a@example.test", subject="Pending", content_hash="p1"))
        db.commit()

    class NeverCalled:
        def classify_batch(self, *_args):
            raise AssertionError("A paused job must not analyze another batch")

    job_runner._pause_requests.add(901)
    try:
        with pytest.raises(JobPaused):
            classification_module.classify_pending_emails(901, classifier=NeverCalled())
    finally:
        job_runner._pause_requests.discard(901)
    with session_factory() as db:
        assert classification_module.pending_analysis_count(db) == 1


class PagedGmail:
    """Two pages of one message each; records which page tokens were asked for."""

    def __init__(self):
        self.requested_tokens = []

    def users(self):
        return self

    def getProfile(self, **_kwargs):
        return SimpleNamespace(execute=lambda: {"emailAddress": "me@example.test", "historyId": "h1"})

    def messages(self):
        return self

    def list(self, pageToken=None, **_kwargs):
        self.requested_tokens.append(pageToken)
        page = {None: {"messages": [{"id": "m1"}], "nextPageToken": "page-2", "resultSizeEstimate": 2},
                "page-2": {"messages": [{"id": "m2"}], "resultSizeEstimate": 2}}[pageToken]
        return SimpleNamespace(execute=lambda: page)

    def get(self, id, **_kwargs):
        message = {
            "id": id, "threadId": f"t-{id}", "internalDate": "1764244800000", "labelIds": ["INBOX"],
            "payload": {"mimeType": "text/plain", "headers": [{"name": "From", "value": "a@example.test"}],
                        "body": {"data": "SGk"}},
        }
        return SimpleNamespace(execute=lambda: message)


def test_paused_import_resumes_from_the_saved_page(session_factory, monkeypatch):
    monkeypatch.setattr(sync_module, "SessionLocal", session_factory)
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **_kwargs: None)
    gmail = PagedGmail()

    job_runner._pause_requests.add(902)
    try:
        with pytest.raises(JobPaused):
            sync_module.GmailSyncService(gmail=gmail).run(job_id=902)
    finally:
        job_runner._pause_requests.discard(902)
    with session_factory() as db:
        state = db.get(SyncState, 1)
        assert state.full_sync_page_token == "page-2"
        assert state.status == "sync_incomplete"
        assert set(db.scalars(select(Email.gmail_id))) == {"m1"}

    sync_module.GmailSyncService(gmail=gmail).run(job_id=903, continue_sync=True)

    assert gmail.requested_tokens == [None, "page-2"]
    with session_factory() as db:
        assert set(db.scalars(select(Email.gmail_id))) == {"m1", "m2"}
        assert db.get(SyncState, 1).status == "connected"


def test_pause_endpoint_only_accepts_running_import_or_analysis(client):
    def seed(db):
        organize = ProcessingJob(job_type="knowledge_organize_categories", status="running")
        finished = ProcessingJob(job_type="ai_classification", status="completed")
        db.add_all([organize, finished])
        db.flush()
        return organize.id, finished.id

    organize_id, finished_id = _seed(seed)
    assert client.post(f"/api/v1/jobs/{organize_id}/pause").status_code == 409
    assert client.post(f"/api/v1/jobs/{finished_id}/pause").status_code == 409
    assert client.post("/api/v1/jobs/99999/pause").status_code == 404


def test_job_runner_records_a_paused_job(monkeypatch, session_factory):
    monkeypatch.setattr(jobs_module, "SessionLocal", session_factory)
    runner = jobs_module.JobRunner()

    def handler(job_id):
        runner._pause_requests.add(job_id)
        runner.check_pause(job_id)

    job = runner.start("ai_classification", handler)
    runner._executor.shutdown(wait=True)
    with session_factory() as db:
        saved = db.get(ProcessingJob, job.id)
        assert saved.status == "paused"
        assert saved.message.startswith("Paused")
