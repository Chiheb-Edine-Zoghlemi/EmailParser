"""Cleanup suggestions, actions with undo, unsubscribe, snooze and never, and rules."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.database.session import get_db
from app.main import app
from app.models import ActionHistory, Category, Classification, CleanupProposal, CleanupRule, Email, Entity, GmailAccount
from app.models.models import email_entities
from app.services.cleanup import actions as actions_module
from app.services.cleanup.actions import parse_list_unsubscribe, run_rules, unsubscribe
from app.services.cleanup.recommendations import scan_archive_promotions

OLD = datetime.now(UTC) - timedelta(days=60)


def _seed(callback):
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        result = callback(db)
        db.commit()
        return result
    finally:
        generator.close()


def _email(db, gmail_id, *, account_id=1, sender="news@shop.test", read=False, newsletter=True, labels=("INBOX",),
           received=OLD, importance=10, requires_action=False, attachments=False, analyzed=True, category=None, entity=None):
    email = Email(
        gmail_id=gmail_id, account_id=account_id, sender_email=sender, sender_name="Shop", subject=f"Deal {gmail_id}",
        is_read=read, is_in_inbox="INBOX" in labels, gmail_labels=list(labels), received_at=received, has_attachments=attachments,
        list_unsubscribe="<https://shop.test/unsub>, <mailto:unsub@shop.test>" if newsletter else None,
        list_unsubscribe_one_click=newsletter,
    )
    if analyzed:
        email.classifications.append(Classification(main_category="Shopping", importance_score=importance, urgency_score=0, requires_action=requires_action))
    if category is not None:
        email.categories.append(category)
    db.add(email)
    db.flush()
    if entity is not None:
        db.execute(email_entities.insert().values(email_id=email.id, entity_id=entity.id, is_primary=True))
    return email


def _shop(db, count=6, **kwargs):
    db.add(GmailAccount(id=1, email="me@home.test", token_file="credentials/none.json", allow_modifications=True))
    shop = Entity(name="Shop", normalized_name="shop", entity_type="company")
    db.add(shop)
    db.flush()
    return [_email(db, f"s{index}", entity=shop, **kwargs) for index in range(count)]


class FakeGmail:
    def __init__(self):
        self.calls = []

    def users(self):
        return self

    def messages(self):
        return self

    def batchModify(self, userId, body):
        self.calls.append(("batchModify", body))
        return SimpleNamespace(execute=lambda: {})

    def trash(self, userId, id):
        self.calls.append(("trash", id))
        return SimpleNamespace(execute=lambda: {})

    def untrash(self, userId, id):
        self.calls.append(("untrash", id))
        return SimpleNamespace(execute=lambda: {})


@pytest.fixture
def gmail(monkeypatch):
    fake = FakeGmail()
    monkeypatch.setattr(actions_module, "gmail_client", lambda *_args, **_kwargs: fake)
    return fake


def test_scan_groups_by_entity_includes_ignored_mail_and_skips_protected(client):
    def seed(db):
        protected = Category(name="Bills", normalized_name="bills", protected=True)
        db.add(protected)
        emails = _shop(db, 5)
        _email(db, "starred", labels=("INBOX", "STARRED"))
        _email(db, "attachment", attachments=True)
        _email(db, "action", requires_action=True)
        _email(db, "bills", category=protected)
        _email(db, "new", received=datetime.now(UTC))
        _email(db, "unanalyzed", analyzed=False)
        _email(db, "plain", newsletter=False)  # not a newsletter, not in Promotions
        emails[0].is_read = True
        return [email.id for email in emails]

    ids = _seed(seed)
    response = client.post("/api/v1/cleanup/scan")
    assert response.json()["created"] == 1

    item = client.get("/api/v1/cleanup/proposals").json()["items"][0]
    assert item["group_name"] == "Shop" and item["kind"] == "newsletter"
    assert item["email_count"] == 5 and item["unread_count"] == 4
    assert item["can_unsubscribe"] and item["one_click_unsubscribe"]
    assert item["recent_total"] == 5 and item["recent_opened"] == 1
    assert sorted(sample["id"] for sample in client.get(f"/api/v1/cleanup/proposals/{item['id']}/emails").json()) == sorted(ids)


def test_archive_chosen_emails_then_undo(client, gmail):
    ids = _seed(lambda db: [email.id for email in _shop(db, 6)])
    client.post("/api/v1/cleanup/scan")
    proposal = client.get("/api/v1/cleanup/proposals").json()["items"][0]

    response = client.post(f"/api/v1/cleanup/proposals/{proposal['id']}/apply", json={"action": "archive", "email_ids": ids[:2]})
    body = response.json()
    assert response.status_code == 200 and body["succeeded"] == 2 and body["status"] == "proposed"
    assert gmail.calls == [("batchModify", {"ids": ["s0", "s1"], "removeLabelIds": ["INBOX"]})]
    assert client.get("/api/v1/cleanup/proposals").json()["items"][0]["email_count"] == 4

    batch = client.get("/api/v1/cleanup/history").json()["items"][0]
    assert batch["action"] == "archive" and batch["succeeded"] == 2 and batch["can_undo"]
    assert client.post(f"/api/v1/cleanup/history/{batch['batch_id']}/undo").status_code == 200
    assert gmail.calls[-1] == ("batchModify", {"ids": ["s0", "s1"], "addLabelIds": ["INBOX"]})
    assert client.get(f"/api/v1/emails/{ids[0]}").json()["gmail_labels"] == ["INBOX"]
    assert client.get("/api/v1/cleanup/history").json()["items"][0]["can_undo"] is False


def test_trash_whole_group_and_undo(client, gmail):
    _seed(lambda db: _shop(db, 5))
    client.post("/api/v1/cleanup/scan")
    proposal_id = client.get("/api/v1/cleanup/proposals").json()["items"][0]["id"]

    body = client.post(f"/api/v1/cleanup/proposals/{proposal_id}/apply", json={"action": "trash"}).json()
    assert body["succeeded"] == 5 and body["status"] == "completed"
    assert [call[0] for call in gmail.calls] == ["trash"] * 5
    batch_id = body["batch_id"]
    client.post(f"/api/v1/cleanup/history/{batch_id}/undo")
    assert [call[0] for call in gmail.calls[5:]] == ["untrash"] * 5


def test_actions_need_permission_for_the_account(client):
    def seed(db):
        _shop(db, 5)
        db.get(GmailAccount, 1).allow_modifications = False

    _seed(seed)
    client.post("/api/v1/cleanup/scan")
    proposal_id = client.get("/api/v1/cleanup/proposals").json()["items"][0]["id"]
    response = client.post(f"/api/v1/cleanup/proposals/{proposal_id}/apply", json={"action": "archive"})
    assert response.status_code == 409 and "Allow cleanup actions" in response.json()["detail"]


def test_never_and_snooze_hide_a_sender_until_restored(client):
    _seed(lambda db: _shop(db, 5))
    client.post("/api/v1/cleanup/scan")
    proposal_id = client.get("/api/v1/cleanup/proposals").json()["items"][0]["id"]

    assert client.post(f"/api/v1/cleanup/proposals/{proposal_id}/never").status_code == 200
    client.post("/api/v1/cleanup/scan")
    assert client.get("/api/v1/cleanup/proposals").json()["items"] == []
    hidden = client.get("/api/v1/cleanup/dismissed").json()["items"]
    assert [(item["kind"], item["label"]) for item in hidden] == [("never", "Shop")]

    client.post(f"/api/v1/cleanup/dismissed/never/{hidden[0]['id']}/restore")
    client.post("/api/v1/cleanup/scan")
    proposal_id = client.get("/api/v1/cleanup/proposals").json()["items"][0]["id"]
    client.post(f"/api/v1/cleanup/proposals/{proposal_id}/snooze")
    client.post("/api/v1/cleanup/scan")
    assert client.get("/api/v1/cleanup/proposals").json()["items"] == []
    assert client.get("/api/v1/cleanup/dismissed").json()["items"][0]["kind"] == "snoozed"


def test_rule_archives_old_emails_after_import(client, gmail):
    def seed(db):
        _shop(db, 5)
        return None

    _seed(seed)
    client.post("/api/v1/cleanup/scan")
    proposal_id = client.get("/api/v1/cleanup/proposals").json()["items"][0]["id"]
    rule = client.post(f"/api/v1/cleanup/proposals/{proposal_id}/rule", json={"action": "archive", "min_age_days": 30}).json()
    assert rule["label"] == "Shop" and rule["enabled"]

    def run(db):
        _email(db, "s-new", entity=db.query(Entity).one())
        return run_rules(db, 1)

    assert _seed(run) == 6
    assert gmail.calls[0][1]["removeLabelIds"] == ["INBOX"] and len(gmail.calls[0][1]["ids"]) == 6
    rules = client.get("/api/v1/cleanup/rules").json()
    assert rules[0]["applied_count"] == 6
    assert client.patch(f"/api/v1/cleanup/rules/{rule['id']}", json={"enabled": False}).json()["enabled"] is False
    assert client.get("/api/v1/cleanup/history").json()["items"][0]["by_rule"] is True
    assert client.delete(f"/api/v1/cleanup/rules/{rule['id']}").status_code == 200


def test_unsubscribe_methods_and_private_hosts():
    https, mailto = parse_list_unsubscribe("<mailto:a@b.test>, <https://news.example/u?id=1>")
    assert https == ["https://news.example/u?id=1"] and mailto == ["mailto:a@b.test"]

    posted = []
    email = SimpleNamespace(list_unsubscribe="<https://news.example/u>", list_unsubscribe_one_click=True)
    actions_module_public = actions_module._public_host
    try:
        actions_module._public_host = lambda _url: True
        assert unsubscribe(email, post=posted.append).method == "one_click"
        assert posted == ["https://news.example/u"]
        # A link pointing into the local network is never contacted from here.
        actions_module._public_host = lambda _url: False
        assert unsubscribe(email, post=posted.append).method == "link"
    finally:
        actions_module._public_host = actions_module_public
    assert actions_module._public_host("https://127.0.0.1/unsub") is False
    assert unsubscribe(SimpleNamespace(list_unsubscribe="<mailto:x@y.test>", list_unsubscribe_one_click=False)).method == "mailto"
    with pytest.raises(LookupError):
        unsubscribe(SimpleNamespace(list_unsubscribe=None, list_unsubscribe_one_click=False))


def test_protected_category_can_be_toggled_in_knowledge(client):
    category_id = _seed(lambda db: (db.add(Category(name="Shopping", normalized_name="shopping")), db.flush(), db.query(Category).one().id)[2])
    response = client.patch(f"/api/v1/knowledge/concepts/categories/{category_id}", json={"protected": True})
    assert response.status_code == 200 and response.json()["protected"] is True
    section = client.get("/api/v1/knowledge/sections/categories").json()
    assert section["concepts"][0]["protected"] is True


def test_unused_models_import():
    assert CleanupProposal and CleanupRule and ActionHistory
