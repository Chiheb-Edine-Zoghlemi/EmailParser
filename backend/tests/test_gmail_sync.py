from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.models import Email, SyncState
from app.services.gmail import sync as sync_module
from app.services.jobs import job_runner


class FakeRequest:
    def __init__(self, value):
        self.value = value

    def execute(self):
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class FakeMessages:
    def __init__(self, values):
        self.values = values

    def list(self, **_kwargs):
        return FakeRequest(self.values.get("list", {}))

    def get(self, *, id, **_kwargs):
        return FakeRequest(self.values.get(id, KeyError(id)))


class FakeHistory:
    def __init__(self, response):
        self.response = response

    def list(self, **_kwargs):
        return FakeRequest(self.response)


class FakeUsers:
    def __init__(self, values, history=None, profile=None):
        self._messages = FakeMessages(values)
        self._history = FakeHistory(history or {})
        self._profile = profile or {}

    def messages(self):
        return self._messages

    def history(self):
        return self._history

    def getProfile(self, **_kwargs):
        return FakeRequest(self._profile)


class FakeGmail:
    def __init__(self, users):
        self._users = users

    def users(self):
        return self._users


def _message(gmail_id: str, labels: list[str] | None = None):
    return {
        "id": gmail_id,
        "threadId": f"thread-{gmail_id}",
        "internalDate": "1764244800000",
        "snippet": "A local sync fixture",
        "labelIds": labels or ["INBOX"],
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": "Sender <sender@example.test>"},
                {"name": "Subject", "value": f"Message {gmail_id}"},
            ],
            "body": {"data": "SGVsbG8gZnJvbSBHbWFpbA"},
        },
    }


@pytest.fixture
def isolated_sync_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(sync_module, "SessionLocal", factory)
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **_kwargs: None)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_initial_sync_imports_messages_and_saves_history_checkpoint(isolated_sync_db):
    gmail = FakeGmail(
        FakeUsers(
            {
                "list": {"messages": [{"id": "message-1"}], "resultSizeEstimate": 1},
                "message-1": _message("message-1"),
            },
            profile={"emailAddress": "owner@example.test", "historyId": "history-before-list"},
        )
    )

    sync_module.GmailSyncService(gmail=gmail).run(job_id=11)

    with isolated_sync_db() as db:
        message = db.scalar(select(Email).where(Email.gmail_id == "message-1"))
        state = db.get(SyncState, 1)
        assert message is not None
        assert message.sender_email == "sender@example.test"
        assert message.body_text == "Hello from Gmail"
        assert state is not None
        assert state.account_email == "owner@example.test"
        assert state.history_id == "history-before-list"
        assert state.status == "connected"
        assert state.last_successful_sync_at is not None


def test_incremental_sync_fetches_only_changed_messages(isolated_sync_db):
    with isolated_sync_db() as db:
        # Incremental import only applies after one completed import.
        db.add(SyncState(id=1, account_email="owner@example.test", history_id="history-1", status="connected", last_successful_sync_at=datetime(2026, 1, 1, tzinfo=UTC)))
        db.add(Email(gmail_id="existing-message", sender_email="sender@example.test", subject="Old"))
        db.commit()

    gmail = FakeGmail(
        FakeUsers(
            {"added-message": _message("added-message")},
            history={
                "historyId": "history-2",
                "history": [{"messagesAdded": [{"message": {"id": "added-message"}}]}],
            },
        )
    )

    sync_module.GmailSyncService(gmail=gmail).run(job_id=12)

    with isolated_sync_db() as db:
        ids = set(db.scalars(select(Email.gmail_id)).all())
        state = db.get(SyncState, 1)
        assert ids == {"existing-message", "added-message"}
        assert state is not None
        assert state.history_id == "history-2"
        assert state.last_successful_sync_at is not None


class CountingGmail:
    """A mailbox of 250 messages (30 spam, 20 trash) whose list API underestimates."""

    def __init__(self, pages):
        self.pages = pages

    def users(self):
        return self

    def getProfile(self, **_kwargs):
        return FakeRequest({"emailAddress": "me@example.test", "historyId": "h1", "messagesTotal": 250})

    def labels(self):
        return self

    def messages(self):
        return self

    def get(self, *, id, **kwargs):
        if "userId" in kwargs and id in {"SPAM", "TRASH"}:
            return FakeRequest({"messagesTotal": 30 if id == "SPAM" else 20})
        return FakeRequest(_message(id))

    def list(self, pageToken=None, **_kwargs):
        return FakeRequest(self.pages[pageToken])


def test_import_progress_uses_the_real_mailbox_total(isolated_sync_db, monkeypatch):
    progress = []
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **kwargs: progress.append(kwargs))
    pages = {
        None: {"messages": [{"id": "m1"}], "nextPageToken": "p2", "resultSizeEstimate": 201},
        "p2": {"messages": [{"id": "m2"}], "resultSizeEstimate": 201},
    }

    sync_module.GmailSyncService(gmail=CountingGmail(pages)).run(job_id=21)

    totals = [item for item in progress if item.get("total_delta")]
    assert totals == [{"total_delta": 200, "completed_delta": 0, "message": "Importing 200 emails"}]
    assert not any(item.get("total_items") == 201 for item in progress)
    assert [item["message"] for item in progress if item.get("completed_delta")] == ["Imported 1 of 200 emails", "Imported 2 of 200 emails"]


def test_resumed_import_counts_emails_already_saved(isolated_sync_db, monkeypatch):
    progress = []
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **kwargs: progress.append(kwargs))
    with isolated_sync_db() as db:
        db.add(SyncState(id=1, status="sync_incomplete", full_sync_generation="gen-1", full_sync_page_token="p2", full_sync_base_history_id="h1"))
        db.add(Email(gmail_id="m1", account_id=1, sender_email="a@b", sync_generation="gen-1"))
        db.commit()
    pages = {"p2": {"messages": [{"id": "m2"}], "resultSizeEstimate": 201}}

    sync_module.GmailSyncService(gmail=CountingGmail(pages)).run(job_id=22, continue_sync=True)

    assert {"total_delta": 200, "completed_delta": 1, "message": "Importing 200 emails (1 already saved)"} in progress
    assert any(item.get("message") == "Imported 2 of 200 emails" for item in progress)


def test_search_index_triggers_allow_delete_and_update():
    """Regression: the old triggers made every email delete fail with 'SQL logic error'."""
    import sqlite3

    from app.database.search_index import install

    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE emails (id INTEGER PRIMARY KEY, subject TEXT, sender_email TEXT, body_text TEXT, snippet TEXT)")
    install(connection.execute)
    connection.execute("INSERT INTO emails VALUES (1, 'Invoice June', 'a@b', 'pay now', 'pay')")
    connection.execute("INSERT INTO emails VALUES (2, 'Newsletter', 'c@d', 'hello', 'hi')")

    connection.execute("UPDATE emails SET subject = 'Receipt June' WHERE id = 1")
    assert connection.execute("SELECT rowid FROM emails_fts WHERE emails_fts MATCH 'receipt'").fetchall() == [(1,)]
    assert connection.execute("SELECT rowid FROM emails_fts WHERE emails_fts MATCH 'invoice'").fetchall() == []
    connection.execute("DELETE FROM emails WHERE id = 2")
    assert connection.execute("SELECT count(*) FROM emails_fts").fetchone() == (1,)


def test_new_account_with_a_history_id_still_gets_a_full_import(isolated_sync_db, monkeypatch):
    """Regression: connecting saved a history id, so the first import only looked for changes and found none."""
    monkeypatch.setattr(job_runner, "set_progress", lambda *_args, **_kwargs: None)
    with isolated_sync_db() as db:
        db.add(SyncState(id=1, account_email="me@example.test", history_id="h-at-connect", status="connected"))
        db.commit()
    pages = {None: {"messages": [{"id": "m1"}, {"id": "m2"}], "resultSizeEstimate": 2}}
    service = sync_module.GmailSyncService(gmail=CountingGmail(pages))

    service.run(job_id=31)

    assert service.mode == "first import"
    assert service.counts["new"] == 2
    with isolated_sync_db() as db:
        assert db.get(SyncState, 1).last_successful_sync_at is not None
