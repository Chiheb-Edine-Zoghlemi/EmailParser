"""Multiple Gmail accounts, the account filter, entity organization, and attachments."""

import base64
from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.routes import emails as emails_routes
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models import Attachment, Classification, ConceptAlias, Email, Entity, GmailAccount, SyncState
from app.models.models import email_entities
from app.schemas.ai import EntityAssignment, EntityAssignmentBatch
from app.services.gmail import accounts as accounts_module
from app.services.gmail import sync as sync_module
from app.services.gmail.attachments import fetch_attachment
from app.services.gmail.mime import parse_gmail_message
from app.services.jobs import job_runner
from app.services.knowledge.labels import record_labels
from app.services.knowledge.organizer import organize_labels


def _seed(callback):
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        result = callback(db)
        db.commit()
        return result
    finally:
        generator.close()


def _email(db, gmail_id, account_id, *, unread=False, category="Finance", attachments=()):
    email = Email(gmail_id=gmail_id, account_id=account_id, sender_email=f"{gmail_id}@example.test", subject=gmail_id,
                  is_read=not unread, has_attachments=any(not inline for _, inline in attachments), content_hash=gmail_id)
    email.classifications.append(Classification(main_category=category, importance_score=10, urgency_score=0))
    for filename, inline in attachments:
        email.attachments.append(Attachment(filename=filename, mime_type="application/pdf", is_inline=inline))
    db.add(email)
    db.flush()
    return email


def _two_accounts(db):
    db.add_all([
        GmailAccount(id=1, email="me@work.test", token_file="credentials/none-1.json"),
        GmailAccount(id=2, email="me@home.test", token_file="credentials/none-2.json"),
    ])
    db.flush()
    _email(db, "w1", 1, unread=True)
    _email(db, "w2", 1)
    _email(db, "h1", 2, unread=True, category="Travel")


def test_accounts_list_and_filters(client):
    _seed(_two_accounts)

    accounts = client.get("/api/v1/accounts").json()
    assert [(item["email"], item["email_count"], item["unread_count"], item["signed_in"]) for item in accounts] == [
        ("me@work.test", 2, 1, False), ("me@home.test", 1, 1, False),
    ]
    assert client.get("/api/v1/emails").json()["total"] == 3
    assert [item["subject"] for item in client.get("/api/v1/emails", params={"account_id": 2}).json()["items"]] == ["h1"]
    stats = client.get("/api/v1/dashboard", params={"account_id": 1}).json()["stats"]
    assert (stats["total_emails"], stats["unread_emails"]) == (2, 1)
    categories = client.get("/api/v1/explorers/categories", params={"account_id": 2}).json()["items"]
    assert [item["name"] for item in categories] == ["Travel"]


def test_removing_an_account_removes_only_its_emails(client):
    _seed(_two_accounts)

    response = client.delete("/api/v1/accounts/1")

    assert response.status_code == 200
    assert response.json()["removed_emails"] == 2
    assert [item["subject"] for item in client.get("/api/v1/emails").json()["items"]] == ["h1"]
    assert [item["email"] for item in client.get("/api/v1/accounts").json()] == ["me@home.test"]
    assert client.delete("/api/v1/accounts/1").status_code == 404


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


class OnePageGmail:
    def users(self):
        return self

    def getProfile(self, **_kwargs):
        return SimpleNamespace(execute=lambda: {"emailAddress": "me@work.test", "historyId": "h1"})

    def messages(self):
        return self

    def list(self, **_kwargs):
        return SimpleNamespace(execute=lambda: {"messages": [{"id": "w1"}], "resultSizeEstimate": 1})

    def get(self, id, **_kwargs):
        message = {"id": id, "threadId": f"t-{id}", "internalDate": "1764244800000", "labelIds": ["INBOX"],
                   "payload": {"mimeType": "text/plain", "headers": [{"name": "From", "value": "a@example.test"}], "body": {"data": "SGk"}}}
        return SimpleNamespace(execute=lambda: message)


def test_full_refresh_of_one_account_keeps_other_accounts(session_factory, monkeypatch):
    monkeypatch.setattr(sync_module, "SessionLocal", session_factory)
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **_kwargs: None)
    with session_factory() as db:
        db.add_all([Email(gmail_id="old-work", account_id=1, sender_email="x@y"), Email(gmail_id="home", account_id=2, sender_email="x@y")])
        db.commit()

    sync_module.GmailSyncService(gmail=OnePageGmail(), account_id=1).run(job_id=1, force_full=True)

    with session_factory() as db:
        assert {(email.gmail_id, email.account_id) for email in db.scalars(select(Email))} == {("w1", 1), ("home", 2)}
        assert db.get(SyncState, 1).status == "connected"
        assert db.get(SyncState, 2) is None


def test_connect_adds_a_second_account_with_its_own_token(session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(accounts_module, "SessionLocal", session_factory)
    saved = []
    monkeypatch.setattr(accounts_module, "authenticate_interactively", lambda *_args, **_kwargs: "creds")
    monkeypatch.setattr(accounts_module, "build_client", lambda _creds: OnePageGmail())
    monkeypatch.setattr(accounts_module, "save_token", lambda path, _creds: saved.append(path.name))
    with session_factory() as db:
        db.add(GmailAccount(id=1, email="me@home.test", token_file="credentials/token.json"))
        db.commit()

    accounts_module.connect_account(1)
    accounts_module.connect_account(1)  # signing in again reuses the account

    with session_factory() as db:
        accounts = list(db.scalars(select(GmailAccount).order_by(GmailAccount.id)))
        assert [(account.email, account.token_file) for account in accounts] == [
            ("me@home.test", "credentials/token.json"), ("me@work.test", "credentials/token-2.json"),
        ]
        assert db.get(SyncState, 2).account_email == "me@work.test"
    assert saved == ["token-2.json", "token-2.json"]


class EntityGemini:
    def __init__(self, answers):
        self.answers = answers
        self.prompts = []

    def generate(self, prompt, schema, **_kwargs):
        assert schema is EntityAssignmentBatch
        self.prompts.append(prompt)
        return EntityAssignmentBatch(assignments=[EntityAssignment(label_id=index, entity=name, entity_type=kind) for index, (name, kind) in enumerate(self.answers)])


def test_entity_organization_merges_spellings_and_marks_the_sender(session_factory):
    with session_factory() as db:
        db.add(Entity(name="Amazon", normalized_name="amazon", entity_type="company"))
        first = Email(gmail_id="a1", sender_email="orders@amazon.de", subject="Order", content_hash="a1")
        second = Email(gmail_id="a2", sender_email="news@shop.test", subject="Deal", content_hash="a2")
        db.add_all([first, second])
        db.flush()
        record_labels(db, first, category=None, document_type=None, keywords=[], entities=[("Amazon.de", "company", True)])
        record_labels(db, second, category=None, document_type=None, keywords=[], entities=[("AMAZON EU SARL", "company", False), ("Shop Test", "brand", True)])
        db.commit()

    # Unassigned names in alphabetical order: "amazon de", "amazon eu sarl", "shop test".
    gemini = EntityGemini([("Amazon", "company"), ("Amazon", "company"), ("Shop Test", "brand")])
    result = organize_labels("entity", "full", gemini=gemini, session_factory=session_factory)

    assert '"Amazon"' in gemini.prompts[0]  # the known entity is offered as a candidate
    assert result.created == 1
    with session_factory() as db:
        assert sorted(entity.name for entity in db.scalars(select(Entity))) == ["Amazon", "Shop Test"]
        links = {
            (email_id, name, bool(primary))
            for email_id, name, primary in db.execute(
                select(email_entities.c.email_id, Entity.name, email_entities.c.is_primary).join(Entity, Entity.id == email_entities.c.entity_id)
            )
        }
        assert links == {(1, "Amazon", True), (2, "Amazon", False), (2, "Shop Test", True)}
        assert db.scalar(select(ConceptAlias.alias).where(ConceptAlias.alias == "Amazon.de")) == "Amazon.de"


def test_knowledge_has_an_entities_section(client):
    def seed(db):
        email = _email(db, "e1", None)
        record_labels(db, email, category=None, document_type=None, keywords=[], entities=[("Acme Bank", "organization", True)])

    _seed(seed)
    section = client.get("/api/v1/knowledge/sections/entities").json()
    assert [item["name"] for item in section["discoveries"]] == ["Acme Bank"]

    response = client.post("/api/v1/knowledge/concepts/entities", json={"name": "Acme Bank", "entity_type": "organization"})
    assert response.status_code == 201
    assert response.json()["entity_type"] == "organization"
    section = client.get("/api/v1/knowledge/sections/entities").json()
    assert section["discoveries"] == [] and section["concepts"][0]["email_count"] == 1
    assert client.post("/api/v1/knowledge/concepts/entities", json={"name": "X", "entity_type": "planet"}).status_code == 422


def test_inline_images_are_not_attachments():
    message = {
        "id": "m", "threadId": "t", "internalDate": "1764244800000", "labelIds": [],
        "payload": {"mimeType": "multipart/related", "headers": [{"name": "From", "value": "a@b.test"}], "parts": [
            {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(b"<img src='cid:logo'>").decode()}},
            {"mimeType": "image/png", "filename": "logo.png", "headers": [{"name": "Content-ID", "value": "<logo>"}], "body": {"attachmentId": "x", "size": 10}},
            {"mimeType": "application/pdf", "filename": "invoice.pdf", "headers": [{"name": "Content-Disposition", "value": "attachment"}], "body": {"attachmentId": "y", "size": 99}},
        ]},
    }
    parsed = parse_gmail_message(message)
    assert [(item.filename, item.is_inline) for item in parsed.attachments] == [("logo.png", True), ("invoice.pdf", False)]


def test_attachment_endpoint_opens_safe_types_and_downloads_the_rest(client, monkeypatch):
    def seed(db):
        email = _email(db, "doc", None, attachments=[("invoice.pdf", False), ("page.html", False)])
        email.attachments[1].mime_type = "text/html"
        return email.id, email.attachments[0].id, email.attachments[1].id

    email_id, pdf_id, html_id = _seed(seed)
    monkeypatch.setattr(emails_routes, "fetch_attachment", lambda email, attachment: b"%PDF-1.4" if attachment.id == pdf_id else b"<script>alert(1)</script>")

    pdf = client.get(f"/api/v1/emails/{email_id}/attachments/{pdf_id}")
    assert pdf.status_code == 200 and pdf.content == b"%PDF-1.4"
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline")
    assert client.get(f"/api/v1/emails/{email_id}/attachments/{pdf_id}", params={"download": "true"}).headers["content-disposition"].startswith("attachment")
    html = client.get(f"/api/v1/emails/{email_id}/attachments/{html_id}")
    assert html.headers["content-disposition"].startswith("attachment")
    assert html.headers["content-type"] == "application/octet-stream"
    assert client.get(f"/api/v1/emails/{email_id + 1}/attachments/{pdf_id}").status_code == 404
    detail = client.get(f"/api/v1/emails/{email_id}").json()
    assert {item["filename"]: item["is_inline"] for item in detail["attachments"]} == {"invoice.pdf": False, "page.html": False}


class StaleAttachmentGmail:
    """The stored attachment id fails; the message must be read again."""

    def users(self):
        return self

    def messages(self):
        return self

    def attachments(self):
        return self

    def get(self, **kwargs):
        if "messageId" in kwargs:  # attachments().get
            if kwargs["id"] == "stale":
                return SimpleNamespace(execute=self._not_found)
            return SimpleNamespace(execute=lambda: {"data": base64.urlsafe_b64encode(b"fresh bytes").decode().rstrip("=")})
        payload = {"parts": [{"filename": "a.pdf", "body": {"attachmentId": "fresh"}}]}
        return SimpleNamespace(execute=lambda: {"payload": payload})

    @staticmethod
    def _not_found():
        raise HttpError(SimpleNamespace(status=404, reason="Not found"), b"{}")


def test_fetch_attachment_recovers_when_the_stored_id_is_stale():
    attachment = Attachment(id=7, filename="a.pdf", gmail_attachment_id="stale")
    email = SimpleNamespace(account_id=1, gmail_id="m1", attachments=[attachment])
    assert fetch_attachment(email, attachment, gmail=StaleAttachmentGmail()) == b"fresh bytes"


def test_the_same_gmail_id_can_exist_in_two_accounts(session_factory, monkeypatch):
    monkeypatch.setattr(sync_module, "SessionLocal", session_factory)
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **_kwargs: None)

    sync_module.GmailSyncService(gmail=OnePageGmail(), account_id=1).run(job_id=1)
    sync_module.GmailSyncService(gmail=OnePageGmail(), account_id=2).run(job_id=2)
    sync_module.GmailSyncService(gmail=OnePageGmail(), account_id=1).run(job_id=3, force_full=True)

    with session_factory() as db:
        assert sorted((email.gmail_id, email.account_id) for email in db.scalars(select(Email))) == [("w1", 1), ("w1", 2)]
        assert sorted(thread.account_id for thread in db.scalars(select(sync_module.MailThread))) == [1, 2]
