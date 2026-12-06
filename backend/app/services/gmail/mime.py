import base64
import codecs
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, _attrs) -> None:
        if tag.lower() in {"script", "style", "head", "noscript"}:
            self._ignored_depth += 1
        elif tag.lower() in {"br", "p", "div", "li", "tr", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "head", "noscript"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif tag.lower() in {"p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


@dataclass(frozen=True)
class ParsedAttachment:
    filename: str
    mime_type: str | None
    size_bytes: int | None
    gmail_attachment_id: str | None
    # Images shown inside the email body (logos, signatures), not real files.
    is_inline: bool = False


@dataclass(frozen=True)
class ParsedMessage:
    gmail_id: str
    gmail_thread_id: str | None
    sender_name: str | None
    sender_email: str
    recipient: str
    subject: str
    body_text: str
    body_html: str
    received_at: datetime
    snippet: str
    is_read: bool
    is_in_inbox: bool
    gmail_labels: list[str]
    attachments: list[ParsedAttachment]
    content_hash: str
    # Newsletter headers (RFC 2369 / RFC 8058).
    list_unsubscribe: str | None = None
    list_unsubscribe_one_click: bool = False
    list_id: str | None = None


def _decode_header(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except (LookupError, UnicodeDecodeError, ValueError):
        return value.strip()


_CHARSET = re.compile(r"""charset\s*=\s*["']?([\w.:-]+)""", re.IGNORECASE)


def _charset(content_type: str) -> str | None:
    """The declared character set of a MIME part, when Python knows it."""
    match = _CHARSET.search(content_type or "")
    if not match:
        return None
    name = match.group(1).strip().lower()
    try:
        codecs.lookup(name)
    except LookupError:
        return None
    return name


def _decode_part(data: str | None, charset: str | None = None) -> str:
    """Decode a Gmail body part with its declared charset (UTF-8 when none is given).

    Undeclared bytes that are not valid UTF-8 are almost always Windows-1252
    (a superset of Latin-1), so that is the fallback before replacing bytes.
    """
    if not data:
        return ""
    encoded = data + ("=" * (-len(data) % 4))
    try:
        raw = base64.urlsafe_b64decode(encoded)
    except (ValueError, base64.binascii.Error):
        return ""
    for name in (charset, "utf-8"):
        if name:
            try:
                return raw.decode(name)
            except (UnicodeDecodeError, LookupError):
                pass
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _html_to_text(value: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except Exception:
        return re.sub(r"<[^>]+>", " ", value)
    return "".join(parser.parts)


def _collect_parts(
    part: dict[str, Any], plain: list[str], html: list[str], attachments: list[ParsedAttachment],
    inline_images: dict[str, str],
) -> None:
    filename = _decode_header(part.get("filename"))
    body = part.get("body") or {}
    mime_type = (part.get("mimeType") or "").lower()
    headers = {str(header.get("name") or "").lower(): str(header.get("value") or "") for header in part.get("headers") or []}
    content_id = headers.get("content-id", "").strip().strip("<>").casefold()
    raw_data = body.get("data")
    # Inline Gmail images commonly use CID URLs. Embed only already-fetched raster
    # data and keep a small per-message ceiling so sync does not fetch attachments
    # or inflate the archive unexpectedly.
    if content_id and mime_type in {"image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"} and raw_data and sum(map(len, inline_images.values())) < 2_000_000:
        try:
            image_bytes = base64.urlsafe_b64decode(raw_data + ("=" * (-len(raw_data) % 4)))
            if len(image_bytes) <= 1_000_000 and sum(map(len, inline_images.values())) + len(image_bytes) <= 2_000_000:
                inline_images[content_id] = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        except (ValueError, base64.binascii.Error):
            pass
    if filename:
        disposition = headers.get("content-disposition", "").strip().casefold()
        attachments.append(
            ParsedAttachment(
                filename=filename,
                mime_type=part.get("mimeType"),
                size_bytes=body.get("size"),
                gmail_attachment_id=body.get("attachmentId"),
                is_inline=mime_type.startswith("image/") and (bool(content_id) or disposition.startswith("inline")),
            )
        )
        return

    data = _decode_part(raw_data, _charset(headers.get("content-type", ""))) if mime_type.startswith("text/") else ""
    if mime_type == "text/plain" and data:
        plain.append(data)
    elif mime_type == "text/html" and data:
        html.append(data)

    for child in part.get("parts") or []:
        _collect_parts(child, plain, html, attachments, inline_images)


def _restore_inline_images(value: str, inline_images: dict[str, str]) -> str:
    if not value or not inline_images:
        return value

    def replace(match: re.Match[str]) -> str:
        content_id = unquote(match.group(1)).strip("<>").casefold()
        return inline_images.get(content_id, match.group(0))

    return re.sub(r"cid:([^\"'\s)>]+)", replace, value, flags=re.IGNORECASE)


def _received_at(date_header: str, internal_date: str | None) -> datetime:
    if date_header:
        try:
            value = parsedate_to_datetime(date_header)
            if value.tzinfo is None:
                value = value.replace(tzinfo=UTC)
            return value.astimezone(UTC)
        except (TypeError, ValueError, OverflowError):
            pass
    try:
        return datetime.fromtimestamp(int(internal_date or "0") / 1000, tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return datetime.now(UTC)


def parse_gmail_message(message: dict[str, Any]) -> ParsedMessage:
    payload = message.get("payload") or {}
    header_values = {
        (header.get("name") or "").lower(): _decode_header(header.get("value"))
        for header in payload.get("headers") or []
    }
    from_name, from_address = (getaddresses([header_values.get("from", "")]) or [("", "")])[0]
    sender_name = _decode_header(from_name) or None
    sender_email = from_address.strip().lower()
    # Parse each header on its own and skip empty ones: newer Python releases
    # parse strictly and return nothing at all when any input value is empty.
    recipients = [
        address.strip()
        for header in ("to", "cc", "bcc")
        if header_values.get(header, "").strip()
        for _, address in getaddresses([header_values[header]])
        if address.strip()
    ]

    plain: list[str] = []
    html: list[str] = []
    attachments: list[ParsedAttachment] = []
    inline_images: dict[str, str] = {}
    _collect_parts(payload, plain, html, attachments, inline_images)
    body_html = _restore_inline_images("\n".join(item.strip() for item in html if item.strip()), inline_images)
    body = "\n".join(item.strip() for item in plain if item.strip())
    if not body:
        body = _html_to_text(body_html)
    body = re.sub(r"\n[ \t]+", "\n", body).strip()

    labels = sorted(set(message.get("labelIds") or []))
    subject = header_values.get("subject", "")
    digest_input = "\n".join((sender_email, subject, body)).encode("utf-8", errors="replace")
    list_unsubscribe = header_values.get("list-unsubscribe", "").strip() or None
    one_click = "one-click" in header_values.get("list-unsubscribe-post", "").casefold()
    list_id = header_values.get("list-id", "").strip()[:300] or None
    return ParsedMessage(
        gmail_id=str(message.get("id") or ""),
        gmail_thread_id=message.get("threadId"),
        sender_name=sender_name,
        sender_email=sender_email,
        recipient=", ".join(recipients),
        subject=subject,
        body_text=body,
        body_html=body_html,
        received_at=_received_at(header_values.get("date", ""), message.get("internalDate")),
        snippet=str(message.get("snippet") or "")[:500],
        is_read="UNREAD" not in labels,
        is_in_inbox="INBOX" in labels,
        gmail_labels=labels,
        attachments=attachments,
        content_hash=hashlib.sha256(digest_input).hexdigest(),
        list_unsubscribe=list_unsubscribe[:4000] if list_unsubscribe else None,
        list_unsubscribe_one_click=one_click and bool(list_unsubscribe),
        list_id=list_id,
    )
