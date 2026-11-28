from app.database.session import get_db
from app.main import app
from app.models import Classification, Email


def _seed_email(subject: str, unread: bool = True) -> int:
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    email = Email(
        gmail_id=f"search-{subject.casefold().replace(' ', '-')}",
        sender_email="billing@example.test",
        sender_name="Example Billing",
        subject=subject,
        body_text=f"Message body for {subject}",
        snippet=f"Message body for {subject}",
        is_read=not unread,
        gmail_labels=["INBOX", "UNREAD"] if unread else ["INBOX"],
    )
    email.classifications.append(Classification(
        main_category="FINANCE",
        document_type="INVOICE",
        importance_score=84,
        urgency_score=45,
        requires_action=True,
        requires_reply=False,
        reasoning="Payment is due soon.",
        recommendation="Review the due date.",
        ai_model="test-model",
        extracted_data={"invoice_number": "INV-123"},
    ))
    db.add(email)
    db.commit()
    email_id = email.id
    generator.close()
    return email_id


def test_search_filters_local_archive(client):
    _seed_email("Invoice June")
    _seed_email("Meeting notes", unread=False)

    response = client.get("/api/v1/emails", params={"q": "invoice", "unread": "true", "min_importance": 70})

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["subject"] == "Invoice June"
    assert payload["items"][0]["main_category"] == "FINANCE"
    assert payload["items"][0]["requires_action"] is True


def test_email_detail_includes_body_extraction_and_classification_history(client):
    email_id = _seed_email("Invoice details")

    response = client.get(f"/api/v1/emails/{email_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["body_text"] == "Message body for Invoice details"
    assert payload["extracted_data"]["invoice_number"] == "INV-123"
    assert len(payload["classification_history"]) == 1
