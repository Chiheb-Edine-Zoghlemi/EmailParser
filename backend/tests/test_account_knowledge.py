"""Knowledge per account, bulk Knowledge Center actions, corrections, filters, and related fixes."""

import base64
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import select

from app.api.v1.routes import emails as emails_routes
from app.database.session import get_db
from app.main import app
from app.models import ActionHistory, Category, Classification, Email, GmailAccount, Keyword
from app.services.gmail import sync as sync_module
from app.services.gmail.mime import parse_gmail_message
from app.services.knowledge.labels import apply_labels, record_labels
from app.services.knowledge.taxonomy import seed_default_taxonomy

BASE = "/api/v1/knowledge"


def _seed(callback):
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        result = callback(db)
        db.commit()
        return result
    finally:
        generator.close()


def _accounts(db, *ids):
    for account_id in ids:
        db.add(GmailAccount(id=account_id, email=f"user{account_id}@example.test", token_file=f"token{account_id}.json"))
    db.flush()


def _email(db, gmail_id, account_id, *, category="Other", keywords=(), document_type=None, entities=()):
    email = Email(gmail_id=gmail_id, account_id=account_id, sender_email=f"{gmail_id}@example.test", subject=gmail_id,
                  content_hash=gmail_id)
    db.add(email)
    db.flush()
    record_labels(db, email, category=category, document_type=document_type, keywords=list(keywords),
                  entities=[(name, "company", True) for name in entities])
    email.classifications.append(Classification(main_category=category, document_type=document_type,
                                                importance_score=10, urgency_score=10, extracted_data={}))
    db.flush()
    return email


def _section(client, section, account_id):
    return client.get(f"{BASE}/sections/{section}", params={"account_id": account_id}).json()


def test_same_label_in_two_accounts_gets_separate_concepts(client):
    def seed(db):
        _accounts(db, 1, 2)
        _email(db, "a1", 1, category="Banking", keywords=["invoice"])
        _email(db, "b1", 2, category="Banking", keywords=["invoice"])

    _seed(seed)
    response = client.post(f"{BASE}/sections/keywords/labels/bulk", params={"account_id": 1},
                           json={"labels": ["invoice"], "action": "confirm"})
    assert response.status_code == 200 and response.json()["changed"] == 1

    first, second = _section(client, "keywords", 1), _section(client, "keywords", 2)
    assert [concept["name"] for concept in first["concepts"]] == ["invoice"]
    assert first["discoveries"] == []
    # The other mailbox is untouched: its label is still a discovery.
    assert second["concepts"] == []
    assert [item["name"] for item in second["discoveries"]] == ["invoice"]

    # A concept of one account cannot be used, edited, or deleted through another.
    concept_id = first["concepts"][0]["id"]
    assert client.post(f"{BASE}/sections/keywords/labels/bulk", params={"account_id": 2},
                       json={"labels": ["invoice"], "action": "confirm", "concept_id": concept_id}).status_code == 404
    assert client.delete(f"{BASE}/concepts/keywords/{concept_id}", params={"account_id": 2}).status_code == 404
    # With several accounts, an account must be chosen.
    assert client.get(f"{BASE}/sections/keywords").status_code == 422

    def keywords_by_account(db):
        return sorted((keyword.account_id, keyword.keyword) for keyword in db.scalars(select(Keyword)))

    client.post(f"{BASE}/sections/keywords/labels/bulk", params={"account_id": 2}, json={"labels": ["invoice"], "action": "confirm"})
    assert _seed(keywords_by_account) == [(1, "invoice"), (2, "invoice")]
    emails = client.get("/api/v1/emails", params={"account_id": 2}).json()["items"]
    assert emails[0]["keywords"] == ["invoice"]


def test_bulk_reject_restore_and_delete(client):
    def seed(db):
        _accounts(db, 1)
        _email(db, "a", 1, category="Finance", keywords=["refund", "promo", "spam words"])
        _email(db, "b", 1, category="Finance", keywords=["refund"])

    _seed(seed)
    url = f"{BASE}/sections/keywords/labels/bulk"
    assert client.post(url, json={"labels": ["promo", "spam words"], "action": "reject"}).json()["changed"] == 2
    section = _section(client, "keywords", 1)
    assert [item["name"] for item in section["discoveries"]] == ["refund"]
    assert sorted(item["name"] for item in section["rejected"]) == ["promo", "spam words"]
    # Rejected labels do not count as waiting for review ("Finance" and "refund" still do).
    assert client.get(f"{BASE}/summary").json()["unassigned_label_count"] == 2

    assert client.post(url, json={"labels": ["promo"], "action": "restore"}).json()["changed"] == 1
    assert sorted(item["name"] for item in _section(client, "keywords", 1)["discoveries"]) == ["promo", "refund"]

    body = client.post(url, json={"labels": ["promo", "refund"], "action": "confirm"}).json()
    assert body["changed"] == 2 and body["affected_emails"] == 2
    concepts = _section(client, "keywords", 1)["concepts"]
    assert {concept["name"]: concept["email_count"] for concept in concepts} == {"refund": 2, "promo": 1}

    ids = [concept["id"] for concept in concepts]
    response = client.post(f"{BASE}/concepts/keywords/bulk-delete", json={"concept_ids": ids})
    assert response.status_code == 200 and response.json()["changed"] == 2
    section = _section(client, "keywords", 1)
    assert section["concepts"] == []
    assert sorted(item["name"] for item in section["discoveries"]) == ["promo", "refund"]


def test_bulk_confirm_into_an_existing_concept(client):
    def seed(db):
        _accounts(db, 1)
        db.add(Category(name="Finance", normalized_name="finance", category_type="main", account_id=1))
        _email(db, "a", 1, category="Banking")
        _email(db, "b", 1, category="Bills")

    _seed(seed)
    finance = _section(client, "categories", 1)["concepts"][0]
    body = client.post(f"{BASE}/sections/categories/labels/bulk",
                       json={"labels": ["Banking", "Bills"], "action": "confirm", "concept_id": finance["id"]}).json()
    assert body["affected_emails"] == 2
    finance = _section(client, "categories", 1)["concepts"][0]
    assert finance["email_count"] == 2
    assert sorted(label["name"] for label in finance["labels"]) == ["Banking", "Bills"]


def test_seeding_gives_each_account_its_own_starter_list(client):
    def seed(db):
        _accounts(db, 1, 2)
        seed_default_taxonomy(db, 1)
        seed_default_taxonomy(db, 2)
        seed_default_taxonomy(db, 2)  # running again adds nothing
        return sorted({(c.account_id, c.normalized_name) for c in db.scalars(select(Category))}), db.scalars(select(Category)).all()

    pairs, rows = _seed(seed)
    assert len(rows) == len(pairs) == 30
    assert {account for account, _name in pairs} == {1, 2}


def test_entity_correction_is_kept_after_reapplying_labels(client):
    email_id = _seed(lambda db: (_accounts(db, 1), _email(db, "a", 1, entities=["Amazn"]).id)[1])
    response = client.post(f"/api/v1/emails/{email_id}/feedback",
                           json={"correction_type": "entity", "previous_value": "Amazn", "corrected_value": "Amazon"})
    assert response.status_code == 201

    def entities(db):
        apply_labels(db)
        return [entity.name for entity in db.get(Email, email_id).entities]

    assert _seed(entities) == ["Amazon"]


def test_two_corrections_in_a_row_both_stay(client):
    email_id = _seed(lambda db: (_accounts(db, 1), _email(db, "a", 1, category="Other", keywords=["x"]).id)[1])
    for correction in (
        {"correction_type": "main_category", "previous_value": "Other", "corrected_value": "Finance"},
        {"correction_type": "importance_score", "previous_value": "10", "corrected_value": "90"},
    ):
        assert client.post(f"/api/v1/emails/{email_id}/feedback", json=correction).status_code == 201

    detail = client.get(f"/api/v1/emails/{email_id}").json()
    assert detail["importance_score"] == 90
    assert detail["main_category"] == "Finance"
    section = _section(client, "categories", 1)
    finance = next(concept for concept in section["concepts"] if concept["name"] == "Finance")
    assert finance["user_defined"] is True and finance["email_count"] == 1

    # Later label changes still reach a corrected email.
    def add_keyword(db):
        email = db.get(Email, email_id)
        record_labels(db, email, category="Finance", document_type=None, keywords=["refund"])
        apply_labels(db, email_ids=[email_id])
        return sorted(keyword.keyword for keyword in email.keywords)

    client.post(f"{BASE}/sections/keywords/labels/bulk", json={"labels": ["refund"], "action": "confirm"})
    assert "refund" in _seed(add_keyword)


def test_filters_match_whole_values_and_accept_several(client):
    def seed(db):
        _accounts(db, 1)
        _email(db, "travel", 1, category="Travel")
        _email(db, "travel-insurance", 1, category="Travel Insurance")
        _email(db, "finance", 1, category="Finance", document_type="Invoice")

    _seed(seed)
    subjects = lambda params: sorted(item["subject"] for item in client.get("/api/v1/emails", params=params).json()["items"])
    assert subjects({"category": "travel"}) == ["travel"]
    assert subjects([("category", "Travel"), ("category", "Finance")]) == ["finance", "travel"]
    assert subjects({"document_type": "invoice"}) == ["finance"]

    facets = client.get("/api/v1/emails/facets", params={"account_id": 1}).json()
    assert {item["name"] for item in facets["categories"]} == {"Travel", "Travel Insurance", "Finance"}
    assert facets["document_types"] == [{"name": "Invoice", "email_count": 1}]


def test_attachment_names_with_non_ascii_characters(client, monkeypatch):
    def seed(db):
        email = _email(db, "doc", None)
        from app.models import Attachment
        email.attachments.append(Attachment(filename="Rechnung März.pdf", mime_type="application/pdf"))
        db.flush()
        return email.id, email.attachments[0].id

    email_id, attachment_id = _seed(seed)
    monkeypatch.setattr(emails_routes, "fetch_attachment", lambda email, attachment: b"%PDF")
    disposition = client.get(f"/api/v1/emails/{email_id}/attachments/{attachment_id}").headers["content-disposition"]
    assert disposition.startswith('inline; filename="')
    assert "filename*=UTF-8''Rechnung%20M%C3%A4rz.pdf" in disposition


def test_body_uses_the_declared_charset():
    text = "Grüße aus München"
    raw = {
        "id": "m", "threadId": "t", "internalDate": "1764316800000", "labelIds": ["INBOX"],
        "payload": {
            "mimeType": "text/plain",
            "headers": [{"name": "Content-Type", "value": 'text/plain; charset="iso-8859-1"'}],
            "body": {"data": base64.urlsafe_b64encode(text.encode("latin-1")).decode()},
        },
    }
    assert parse_gmail_message(raw).body_text.strip() == text


def test_dates_come_back_in_utc(client):
    def seed(db):
        email = _email(db, "a", None)
        email.received_at = datetime(2026, 1, 2, 10, 0, tzinfo=timezone(timedelta(hours=2)))
        db.flush()
        return email.id

    email_id = _seed(seed)
    received = client.get(f"/api/v1/emails/{email_id}").json()["received_at"]
    assert datetime.fromisoformat(received.replace("Z", "+00:00")) == datetime(2026, 1, 2, 8, 0, tzinfo=UTC)


def test_import_keeps_an_email_cleanup_trashed_for_undo(client):
    def seed(db):
        _accounts(db, 1)
        email = _email(db, "gone", 1)
        email.gmail_labels = ["INBOX"]
        db.add(ActionHistory(email_id=email.id, action="trash", result="completed"))
        db.flush()
        return email.id

    email_id = _seed(seed)

    def import_trashed(db):
        parsed = parse_gmail_message({"id": "gone", "threadId": "t", "internalDate": "1764316800000",
                                      "labelIds": ["TRASH"], "payload": {"mimeType": "text/plain", "body": {}}})
        result = sync_module._upsert_message(db, parsed, account_id=1)
        email = db.get(Email, email_id)
        return result, email is not None and email.is_trashed

    assert _seed(import_trashed) == ("updated", True)
    assert client.get("/api/v1/emails", params={"account_id": 1}).json()["items"] == []
