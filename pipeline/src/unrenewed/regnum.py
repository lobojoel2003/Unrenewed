"""Copyright registration numbers as printed in the Catalog of Copyright Entries.

Musical compositions were Class E. The catalog prints their numbers in two
styles depending on the era:

* New Series (to 1946): ``E pub. 89964``, ``E unp. 12345``, ``E for. 4567``
* Third Series (1947 on): ``EP89964``, ``EU12345``, ``EF4567``

Renewals are ``R173560`` (``RE`` from 1978). Everything is normalised to the
compact form (``EP89964``) so that a renewal's reference to the original
registration can be matched exactly. OCR confusions inside the digits
(``O`` for ``0``, ``l`` for ``1`` …) are repaired.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class RegClass(StrEnum):
    PUBLISHED = "EP"
    UNPUBLISHED = "EU"
    FOREIGN = "EF"
    RENEWAL = "R"
    RENEWAL_1978 = "RE"

    @property
    def is_renewal(self) -> bool:
        return self in (RegClass.RENEWAL, RegClass.RENEWAL_1978)

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    RegClass.PUBLISHED: "published in the US",
    RegClass.UNPUBLISHED: "registered unpublished",
    RegClass.FOREIGN: "published abroad",
    RegClass.RENEWAL: "renewal",
    RegClass.RENEWAL_1978: "renewal (1978 on)",
}


@dataclass(frozen=True, order=True)
class RegNumber:
    prefix: RegClass
    number: int

    def __str__(self) -> str:
        return f"{self.prefix.value}{self.number}"

    @property
    def is_renewal(self) -> bool:
        return self.prefix.is_renewal


@dataclass(frozen=True)
class RegNumberMatch:
    value: RegNumber
    start: int
    end: int


# Characters OCR commonly produces in place of digits.
_DIGIT_FIX = str.maketrans(
    {
        "O": "0",
        "o": "0",
        "D": "0",
        "l": "1",
        "I": "1",
        "|": "1",
        "i": "1",
        "S": "5",
        "s": "5",
        "B": "8",
        "Z": "2",
        "z": "2",
    }
)
_DIGITISH = r"[0-9OolI|iSBZz]"
# A number: starts with a real digit, 1–7 digit-ish characters with optional single spaces
# (OCR often splits long numbers: "89 964").
# Possessive quantifier + lookahead: never cut a number short to dodge a trailing letter.
_NUMBER = rf"(?P<num>\d(?:{_DIGITISH}|\s(?=\d)){{0,7}}+)(?![A-Za-z])"

_PATTERNS: tuple[tuple[re.Pattern[str], RegClass | None], ...] = (
    # New Series long forms: "E pub. 89964", "E unp. 12345", "E for. 4567" (also "E. pub.")
    (re.compile(rf"\b[EB]\.?\s*pub\.?\s*{_NUMBER}", re.IGNORECASE), RegClass.PUBLISHED),
    (re.compile(rf"\b[EB]\.?\s*unp\.?\s*{_NUMBER}", re.IGNORECASE), RegClass.UNPUBLISHED),
    (re.compile(rf"\b[EB]\.?\s*for\.?\s*{_NUMBER}", re.IGNORECASE), RegClass.FOREIGN),
    # Third Series compact forms: "EP89964", "EU 12345", "EF4567"
    (re.compile(rf"\b[EB](?P<cls>[PUF])\s?{_NUMBER}"), None),
    # Renewals: "R173560", "RE 12345". Require 4+ digits to avoid stray capitals.
    (re.compile(r"\bR(?P<re>E)?\s?(?P<num>[0-9lI|][0-9OolI|iSBZz]{3,6}+)(?![A-Za-z0-9])"), None),
)

_COMPACT_CLASS = {"P": RegClass.PUBLISHED, "U": RegClass.UNPUBLISHED, "F": RegClass.FOREIGN}


def _clean_number(raw: str) -> int | None:
    digits = re.sub(r"\s+", "", raw).translate(_DIGIT_FIX)
    if not digits.isdigit():
        return None
    return int(digits)


def find_regnums(text: str) -> list[RegNumberMatch]:
    """Return every registration number in ``text``, ordered by position."""
    found: list[RegNumberMatch] = []
    taken: list[tuple[int, int]] = []
    for pattern, fixed_class in _PATTERNS:
        for m in pattern.finditer(text):
            start, end = m.span()
            if any(start < t_end and end > t_start for t_start, t_end in taken):
                continue
            number = _clean_number(m.group("num"))
            if number is None or number == 0:
                continue
            if fixed_class is not None:
                cls = fixed_class
            elif "cls" in pattern.groupindex:
                cls = _COMPACT_CLASS[m.group("cls")]
            else:
                cls = RegClass.RENEWAL_1978 if m.group("re") else RegClass.RENEWAL
            found.append(RegNumberMatch(RegNumber(cls, number), start, end))
            taken.append((start, end))
    found.sort(key=lambda r: r.start)
    return found


def parse_regnum(text: str) -> RegNumber | None:
    """Parse a single registration number, e.g. ``"E pub. 89964"`` → ``EP89964``."""
    matches = find_regnums(text.strip())
    return matches[0].value if matches else None


def normalize_regnum(text: str | None) -> str | None:
    """Canonical string form for storage and lookup, or ``None`` if unparseable."""
    if not text:
        return None
    parsed = parse_regnum(text)
    return str(parsed) if parsed else None
