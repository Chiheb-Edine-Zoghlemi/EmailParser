"""Raw label storage, AI organization, and the Knowledge Center API."""

import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models import Category, Classification, ConceptAlias, Email, Entity, ExtractedLabel, Keyword
from app.schemas.ai import (
    BatchEmailExtraction,
    EmailExtraction,
    EmailExtractionBatch,
    GroupProposal,
    LabelAssignment,
    LabelAssignmentBatch,
    ProposedGroup,
)
from app.services.intelligence.classification import EmailClassifier
from app.services.knowledge.labels import apply_labels, build_mapping, record_labels
from app.services.knowledge.organizer import organize_labels


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def _extraction(category: str, keywords: list[str], document_type: str | None = None) -> EmailExtraction:
    return EmailExtraction(
        main_category=category,
        summary=f"About {category}.",
        document_type=document_type,
        keywords=keywords,
        importance_score=40,
        urgency_score=10,
        confidence=0.9,
        requires_action=False,
        requires_reply=False,
        reasoning="Test reasoning.",
        recommendation="Nothing to do.",
    )


def _email(db, gmail_id: str, *, category: str, keywords: list[str] = (), document_type: str | None = None,
           has_attachments: bool = False) -> Email:
    email = Email(gmail_id=gmail_id, sender_email=f"{gmail_id}@example.test", subject=gmail_id,
                  content_hash=gmail_id, has_attachments=has_attachments)
    db.add(email)
    db.flush()
    record_labels(db, email, category=category, document_type=document_type, keywords=list(keywords))
    email.classifications.append(Classification(main_category=category, document_type=document_type,
                                                importance_score=10, urgency_score=10))
    db.flush()
    return email


class ScriptedGemini:
    """Returns prepared responses in order and records every prompt."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.prompts = []

    def generate(self, prompt, response_schema, **_kwargs):
        self.prompts.append(prompt)
        response = self.responses.pop(0)
        assert isinstance(response, response_schema)
        return response


def test_analysis_stores_raw_labels_and_maps_exact_names(session_factory):
    with session_factory() as db:
        db.add(Category(name="Finance", normalized_name="finance", category_type="main"))
        email = Email(gmail_id="raw-1", sender_email="bank@example.test", subject="Statement", content_hash="raw-1")
        db.add(email)
        db.flush()
        gemini = ScriptedGemini(EmailExtractionBatch(results=[
            BatchEmailExtraction(email_id=email.id, extraction=_extraction("FINANCE", ["bank statement", "Bank Statement"], "Statement")),
        ]))

        result = EmailClassifier(gemini=gemini).classify(db, email)
        db.commit()

        labels = {(label.label_type, label.name) for label in email.extracted_labels}
        assert labels == {("main_category", "FINANCE"), ("keyword", "bank statement"), ("document_type", "Statement")}
        assert result.main_category == "Finance"  # mapped onto the concept by name
        assert result.document_type == "Statement"  # no concept yet: the raw label is kept
        assert result.summary == "About FINANCE."
        assert [category.name for category in email.categories] == ["Finance"]
        assert email.keywords == []  # unassigned keywords wait in New discoveries
        assert "Known categories: [\"Finance\"]" in gemini.prompts[0]


def test_full_organization_groups_labels_and_keeps_user_concepts(session_factory):
    with session_factory() as db:
        db.add_all([
            Category(name="Shopping", normalized_name="shopping", category_type="main"),
            Category(name="Family", normalized_name="family", category_type="main", user_defined=True),
        ])
        _email(db, "a", category="Online Shopping")
        _email(db, "b", category="E-commerce")
        _email(db, "c", category="Bank")
        _email(db, "d", category="Family")
        db.commit()

    gemini = ScriptedGemini(
        GroupProposal(groups=[
            ProposedGroup(name="Purchases", description="Things you bought."),
            ProposedGroup(name="Finance", description="Money matters."),
        ]),
        # Labels are offered most used first, then by name: Bank, E-commerce, Online Shopping.
        LabelAssignmentBatch(assignments=[
            LabelAssignment(label_id=0, group="Finance"),
            LabelAssignment(label_id=1, group="Purchases"),
            LabelAssignment(label_id=2, group="Purchases"),
        ]),
    )
    result = organize_labels("main_category", "full", gemini=gemini, session_factory=session_factory)

    assignment_payload = json.loads(gemini.prompts[1].split("\n\n", 1)[1])
    # The label matching the user's own concept is pinned: offered as a group, never re-assigned.
    assert [label["name"] for label in assignment_payload["labels"]] == ["Bank", "E-commerce", "Online Shopping"]
    assert "Family" in [group["name"] for group in assignment_payload["groups"]]
    assert '"fixed_groups": ["Family"]' in gemini.prompts[0]
    assert result.assigned == 3 and result.unassigned == 0
    with session_factory() as db:
        names = set(db.scalars(select(Category.name)))
        assert names == {"Purchases", "Finance", "Family"}  # unused AI concept "Shopping" was merged away
        by_subject = {
            email.subject: db.scalar(
                select(Classification.main_category).where(Classification.email_id == email.id)
            )
            for email in db.scalars(select(Email))
        }
        assert by_subject == {"a": "Purchases", "b": "Purchases", "c": "Finance", "d": "Family"}


def test_new_mode_only_places_unassigned_labels_and_may_add_a_group(session_factory):
    with session_factory() as db:
        finance = Keyword(keyword="finance", normalized_keyword="finance")
        db.add(finance)
        db.flush()
        db.add(ConceptAlias(concept_type="keyword", concept_id=finance.id, alias="banking", source="ai"))
        _email(db, "a", category="Other", keywords=["banking", "hiking"])
        db.commit()

    gemini = ScriptedGemini(LabelAssignmentBatch(assignments=[LabelAssignment(label_id=0, group="outdoors")]))
    result = organize_labels("keyword", "new", gemini=gemini, session_factory=session_factory)

    assert "banking" not in gemini.prompts[0]  # already assigned
    assert result.created == 1
    with session_factory() as db:
        email = db.scalar(select(Email))
        assert sorted(keyword.keyword for keyword in email.keywords) == ["finance", "outdoors"]


def test_new_mode_without_unassigned_labels_skips_gemini(session_factory):
    with session_factory() as db:
        db.add(Keyword(keyword="travel", normalized_keyword="travel"))
        _email(db, "a", category="Other", keywords=["Travel"])
        db.commit()

    result = organize_labels("keyword", "new", gemini=ScriptedGemini(), session_factory=session_factory)

    assert result.skipped is True


def test_user_assignment_overrides_name_match(session_factory):
    with session_factory() as db:
        trips = Category(name="Trips", normalized_name="trips", category_type="main")
        travel = Category(name="Travel", normalized_name="travel", category_type="main")
        db.add_all([trips, travel])
        db.flush()
        db.add(ConceptAlias(concept_type="main_category", concept_id=trips.id, alias="Travel", source="user"))
        email = _email(db, "a", category="Travel")
        apply_labels(db, ("main_category",), [email.id])

        assert build_mapping(db, "main_category", None).sources["travel"] == "user"
        assert [category.name for category in email.categories] == ["Trips"]


def _seed(callback):
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        result = callback(db)
        db.commit()
        return result
    finally:
        generator.close()


def test_section_api_lists_discoveries_and_assigns_labels(client):
    def seed(db):
        db.add(Category(name="Finance", normalized_name="finance", category_type="main"))
        _email(db, "a", category="Banking")
        _email(db, "b", category="Finance")

    _seed(seed)
    section = client.get("/api/v1/knowledge/sections/categories").json()
    assert [item["name"] for item in section["discoveries"]] == ["Banking"]
    finance = next(item for item in section["concepts"] if item["name"] == "Finance")
    assert finance["email_count"] == 1

    response = client.post("/api/v1/knowledge/sections/categories/labels", json={"label": "Banking", "concept_id": finance["id"]})
    assert response.status_code == 200
    assert response.json()["affected_emails"] == 1

    section = client.get("/api/v1/knowledge/sections/categories").json()
    assert section["discoveries"] == []
    finance = next(item for item in section["concepts"] if item["name"] == "Finance")
    assert finance["email_count"] == 2
    assert {label["name"]: label["assigned_by"] for label in finance["labels"]} == {"Banking": "user", "Finance": "name"}
    assert client.get("/api/v1/explorers/categories").json()["items"][0] == {
        "key": "Finance", "name": "Finance", "total_emails": 2, "unread_emails": 0,
    }

    # A label spelled like its concept cannot be unassigned; the concept must change instead.
    response = client.post("/api/v1/knowledge/sections/categories/labels", json={"label": "Finance"})
    assert response.status_code == 409

    # Removing the concept sends its labels back to New discoveries.
    assert client.delete(f"/api/v1/knowledge/concepts/categories/{finance['id']}").status_code == 200
    section = client.get("/api/v1/knowledge/sections/categories").json()
    assert sorted(item["name"] for item in section["discoveries"]) == ["Banking", "Finance"]


def test_create_concept_from_a_discovery(client):
    _seed(lambda db: _email(db, "a", category="Other", keywords=["refund"]))

    response = client.post(
        "/api/v1/knowledge/sections/keywords/labels",
        json={"label": "refund", "new_concept_name": "Refunds"},
    )

    assert response.status_code == 200
    section = client.get("/api/v1/knowledge/sections/keywords").json()
    assert section["discoveries"] == []
    assert section["concepts"][0]["name"] == "Refunds"
    assert section["concepts"][0]["user_defined"] is True
    assert client.get("/api/v1/emails").json()["items"][0]["keywords"] == ["Refunds"]


def test_documents_explorer_only_counts_emails_with_attachments(client):
    def seed(db):
        _email(db, "with-file", category="Finance", document_type="Invoice", has_attachments=True)
        _email(db, "body-only", category="Finance", document_type="Invoice", has_attachments=False)
        _email(db, "ticket", category="Travel", document_type="Flight Ticket", has_attachments=True)

    _seed(seed)
    items = client.get("/api/v1/explorers/documents").json()["items"]

    assert {item["name"]: item["total_emails"] for item in items} == {"Invoice": 1, "Flight Ticket": 1}
    assert client.get("/api/v1/dashboard").json()["stats"]["document_emails"] == 2


def test_entities_list_detail_and_email_filter(client):
    def seed(db):
        amazon = Entity(name="Amazon", normalized_name="amazon", entity_type="company")
        bank = Entity(name="City Bank", normalized_name="city bank", entity_type="organization")
        first = _email(db, "order", category="Shopping")
        second = _email(db, "refund", category="Shopping")
        third = _email(db, "statement", category="Finance")
        first.entities.append(amazon)
        second.entities.append(amazon)
        third.entities.append(bank)
        db.flush()
        db.add(ConceptAlias(concept_type="entity", concept_id=amazon.id, alias="Amazon.de", source="gemini"))
        return amazon.id

    amazon_id = _seed(seed)
    items = client.get("/api/v1/entities").json()["items"]
    assert [(item["name"], item["email_count"]) for item in items] == [("Amazon", 2), ("City Bank", 1)]
    assert items[0]["aliases"] == ["Amazon.de"]

    detail = client.get(f"/api/v1/entities/{amazon_id}").json()
    assert detail["categories"] == [{"name": "Shopping", "email_count": 2}]
    assert len(detail["senders"]) == 2

    emails = client.get("/api/v1/emails", params={"entity": amazon_id}).json()
    assert sorted(item["subject"] for item in emails["items"]) == ["order", "refund"]
    first_id = emails["items"][0]["id"]
    assert client.get(f"/api/v1/emails/{first_id}").json()["entities"] == [
        {"id": amazon_id, "name": "Amazon", "entity_type": "company"},
    ]
    assert client.get("/api/v1/entities/999").status_code == 404


def test_state_changing_requests_need_the_client_header(client):
    response = client.post("/api/v1/cleanup/scan", headers={"X-MailPilot-Client": ""})
    assert response.status_code == 403
    assert client.post("/api/v1/cleanup/scan").status_code == 200  # the fixture sends the header
    assert client.get("/api/v1/health", headers={"X-MailPilot-Client": ""}).status_code == 200


def test_unknown_host_is_rejected(client):
    response = client.get("/api/v1/health", headers={"Host": "attacker.example"})
    assert response.status_code == 400


def test_keyword_correction_survives_reapplying_labels(client):
    email_id = _seed(lambda db: _email(db, "a", category="Other", keywords=["shoping"]).id)

    response = client.post(
        f"/api/v1/emails/{email_id}/feedback",
        json={"correction_type": "keyword", "previous_value": "shoping", "corrected_value": "shopping"},
    )
    assert response.status_code == 201

    def reapply(db):
        apply_labels(db)
        return [keyword.keyword for keyword in db.get(Email, email_id).keywords]

    assert _seed(reapply) == ["shopping"]
    labels = _seed(lambda db: [label.name for label in db.scalars(select(ExtractedLabel).where(ExtractedLabel.label_type == "keyword"))])
    assert labels == ["shopping"]
