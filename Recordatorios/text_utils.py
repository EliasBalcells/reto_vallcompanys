"""Small text helpers."""
import re
import unicodedata


def as_text(value):
    """Return a stripped string; None becomes ''."""
    return "" if value is None else str(value).strip()


def normalize_phrase(text):
    """Lowercase, strip accents and punctuation, for phrase matching."""
    text = unicodedata.normalize("NFD", (text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", "", text).strip()
