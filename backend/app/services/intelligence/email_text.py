import re


def compact_email_text(value: str | None, limit: int | None = None) -> str:
    """Normalize whitespace for AI prompts without changing archived email content."""
    normalized = (value or "").replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")
    normalized = re.sub(r"[\t\f\v ]+", " ", normalized)
    normalized = re.sub(r" *\n *", "\n", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    return normalized[:limit] if limit is not None else normalized
