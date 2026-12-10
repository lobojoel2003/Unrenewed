"""Text normalisation shared by parsing, linking, search and display."""

from __future__ import annotations

import re
import unicodedata

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE = re.compile(r"\s+")
_LEADING_ARTICLE = re.compile(r"^(the|a|an)\s+")
_QUOTES = str.maketrans("“”‘’`", "\"\"'''")  # curly quotes and backticks to straight
_SOFT_HYPHEN = "­"

# Words kept lower case in display titles (unless first or last).
_SMALL_WORDS = frozenset({
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into", "nor", "of", "on",
    "or", "so", "the", "to", "up", "via", "with",
})  # fmt: skip


def strip_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def normalize(s: str | None) -> str:
    """Lower-case, accent-free, punctuation-free, single-spaced text for matching."""
    if not s:
        return ""
    s = strip_accents(s).lower().replace("&", " and ")
    s = s.replace("'", "").replace("’", "")
    s = _PUNCT.sub(" ", s)
    return _SPACE.sub(" ", s).strip()


def title_key(s: str | None) -> str:
    """Normalised title without a leading article, for linking."""
    return _LEADING_ARTICLE.sub("", normalize(s))


def clean_ocr_text(s: str) -> str:
    """Join hyphenated line breaks and collapse whitespace in an OCR'd entry."""
    s = s.replace(_SOFT_HYPHEN, "")
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)
    s = s.replace("\n", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return s.translate(_QUOTES).strip()


def _cap(word: str) -> str:
    # Keep internal apostrophes: AIN'T -> Ain't, O'BRIEN -> O'Brien
    if "'" in word:
        head, _, tail = word.partition("'")
        if len(head) == 1 and head.lower() == "o":
            return head.upper() + "'" + tail.capitalize()
        return head.capitalize() + "'" + tail.lower()
    if "-" in word:
        return "-".join(_cap(p) for p in word.split("-"))
    return word[:1].upper() + word[1:].lower()


def display_title(raw: str | None) -> str:
    """Readable title from an all-capitals catalog heading.

    Mixed-case input is returned unchanged apart from whitespace, so that
    titles already set in sentence case (New Series) keep their styling.
    """
    if not raw:
        return ""
    raw = _SPACE.sub(" ", raw).strip(" .;,")
    letters = [c for c in raw if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.8:
        return raw[:1].upper() + raw[1:]
    words = raw.split(" ")
    out = []
    for i, word in enumerate(words):
        bare = word.strip("\"'(),.;:!?").lower()
        if 0 < i < len(words) - 1 and bare in _SMALL_WORDS:
            out.append(word.lower())
        else:
            out.append(_cap(word))
    return " ".join(out)
