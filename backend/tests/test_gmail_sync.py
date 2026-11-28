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
        db.add(SyncState(id=1, account_email="owner@example.test", history_id="history-1", status="connected"))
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
