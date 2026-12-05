"""Fetch an email attachment from Gmail on demand (files are not stored locally)."""

import base64
from typing import Any

from googleapiclient.errors import HttpError

from app.models import Attachment, Email
from app.services.gmail.auth import gmail_client

# Opened in the browser; everything else is always downloaded. HTML, SVG, and
# XML can run scripts on this app's origin, so they are never shown inline.
SAFE_INLINE_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "text/plain"}


def _decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _parts_named(payload: dict[str, Any], filename: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(part: dict[str, Any]) -> None:
        if (part.get("filename") or "") == filename:
            found.append(part.get("body") or {})
        for child in part.get("parts") or []:
            walk(child)

    walk(payload)
    return found


def fetch_attachment(email: Email, attachment: Attachment, gmail=None) -> bytes:
    if email.account_id is None:
        raise LookupError("This email has no Gmail account.")
    gmail = gmail or gmail_client(email.account_id)
    attachments = gmail.users().messages().attachments()
    if attachment.gmail_attachment_id:
        try:
            data = attachments.get(userId="me", messageId=email.gmail_id, id=attachment.gmail_attachment_id).execute().get("data")
            if data:
                return _decode(data)
        except HttpError as exc:
            if getattr(exc.resp, "status", None) not in {400, 404}:
                raise

    # Attachment ids are not always stable: read the message again and find the
    # part with the same file name (and the same position among equal names).
    message = gmail.users().messages().get(userId="me", id=email.gmail_id, format="full").execute()
    same_name = [item.id for item in email.attachments if item.filename == attachment.filename]
    position = same_name.index(attachment.id) if attachment.id in same_name else 0
    bodies = _parts_named(message.get("payload") or {}, attachment.filename)
    if position >= len(bodies):
        raise LookupError("Gmail no longer has this attachment.")
    body = bodies[position]
    if body.get("data"):
        return _decode(body["data"])
    if body.get("attachmentId"):
        data = attachments.get(userId="me", messageId=email.gmail_id, id=body["attachmentId"]).execute().get("data")
        if data:
            return _decode(data)
    raise LookupError("Gmail returned no data for this attachment.")
