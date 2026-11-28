import base64
from datetime import UTC, datetime

from app.services.gmail.mime import parse_gmail_message


def _encoded(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")


def test_parses_headers_body_attachments_and_gmail_state():
    raw = {
        "id": "gmail-message-1",
        "threadId": "gmail-thread-1",
        "internalDate": "1764316800000",
        "snippet": "Invoice attached",
        "labelIds": ["INBOX", "UNREAD", "CATEGORY_UPDATES"],
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [
                {"name": "From", "value": "Billing <billing@example.test>"},
                {"name": "To", "value": "Herong <herong@example.test>"},
                {"name": "Subject", "value": "Invoice for November"},
                {"name": "Date", "value": "Thu, 27 Nov 2025 12:00:00 +0100"},
            ],
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _encoded("Your invoice is ready.")}},
                {
                    "filename": "invoice.pdf",
                    "mimeType": "application/pdf",
                    "body": {"attachmentId": "attachment-1", "size": 2048},
                },
            ],
        },
    }

    parsed = parse_gmail_message(raw)

    assert parsed.gmail_id == "gmail-message-1"
    assert parsed.gmail_thread_id == "gmail-thread-1"
    assert parsed.sender_email == "billing@example.test"
    assert parsed.sender_name == "Billing"
    assert parsed.recipient == "herong@example.test"
    assert parsed.subject == "Invoice for November"
    assert parsed.body_text == "Your invoice is ready."
    assert parsed.received_at == datetime(2025, 11, 27, 11, 0, tzinfo=UTC)
    assert parsed.is_read is False
    assert parsed.is_in_inbox is True
    assert parsed.attachments[0].filename == "invoice.pdf"
    assert parsed.attachments[0].gmail_attachment_id == "attachment-1"


def test_converts_html_when_plain_text_is_missing():
    raw = {
        "id": "html-only",
        "labelIds": [],
        "payload": {
            "mimeType": "text/html",
            "headers": [],
            "body": {"data": _encoded("<html><body><h1>Hello</h1><script>ignore()</script><p>World</p></body></html>")},
        },
    }

    parsed = parse_gmail_message(raw)

    assert "Hello" in parsed.body_text
    assert "World" in parsed.body_text
    assert "ignore" not in parsed.body_text
