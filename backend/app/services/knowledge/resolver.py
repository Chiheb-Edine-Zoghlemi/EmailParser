"""Shared normalization for knowledge concept names.

Concept matching itself lives in ``labels`` (raw labels mapped to concepts)
and ``organizer`` (AI grouping). Entities used to have their own resolver with
review candidates; they now use the same raw-label pipeline.
"""

import re


def normalize_concept(value: str) -> str:
    """Lowercase, drop punctuation, and collapse spaces: "Amazon.de" -> "amazon de"."""
    value = value.casefold().strip().replace("_", " ")
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))
