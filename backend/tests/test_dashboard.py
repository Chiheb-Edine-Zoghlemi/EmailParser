from app.models import Category, Classification, CleanupProposal, Email


def test_health_reports_api_and_database(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_dashboard_returns_real_empty_state(client):
    response = client.get("/api/v1/dashboard")

    assert response.status_code == 200
    assert response.json()["stats"] == {
        "total_emails": 0,
        "inbox_emails": 0,
        "unread_emails": 0,
        "important_emails": 0,
        "document_emails": 0,
        "emails_requiring_action": 0,
        "cleanup_proposals": 0,
        "unclassified_emails": 0,
        "pending_knowledge_reviews": 0,
        "classification_coverage": 0.0,
    }


def test_dashboard_counts_archive_and_latest_classification(client):
    # This fixture data is created only inside the test database.
    from app.main import app
    from app.database.session import get_db

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    email = Email(
        gmail_id="fixture-1", sender_email="billing@example.test", subject="Invoice",
        is_read=False, is_in_inbox=True, has_attachments=True,
    )
    category = Category(name="Finance", normalized_name="finance", category_type="main")
    email.categories.append(category)
    email.classifications.append(
        Classification(
            main_category="FINANCE",
            document_type="INVOICE",
            importance_score=82,
            urgency_score=24,
            requires_action=True,
        )
    )
    db.add(email)
    db.add(CleanupProposal(group_name="Old promotions", reason="Test fixture"))
    db.commit()
    db_generator.close()

    response = client.get("/api/v1/dashboard")
    body = response.json()

    assert response.status_code == 200
    assert body["stats"]["total_emails"] == 1
    assert body["stats"]["unread_emails"] == 1
    assert body["stats"]["important_emails"] == 1
    assert body["stats"]["document_emails"] == 1
    assert body["stats"]["emails_requiring_action"] == 1
    assert body["stats"]["cleanup_proposals"] == 1
    assert body["stats"]["classification_coverage"] == 100.0
    assert body["categories"][0]["name"] == "Finance"
