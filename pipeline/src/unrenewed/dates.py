"""Dates as printed in the Catalog of Copyright Entries.

Third Series entries use a compact form (``15Nov40``, ``1June38``); New Series
entries spell dates out (``Nov. 15, 1940``). Two-digit years are 19xx: every
date in the catalogs this project reads falls between 1900 and 1977.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_MONTH_RE = (
    r"(?P<mon>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sept?(?:ember)?|[O0]ct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_DAY_DIGITS = r"[0-9lIO|S]"  # OCR reads 1 as l/I/|, 0 as O, 5 as S

# 15Nov40, 15 Nov. 40, 1June1938, l5Nov40 (OCR "l" for "1")
_COMPACT = re.compile(
    rf"(?<![A-Za-z0-9])(?P<day>{_DAY_DIGITS}{{1,2}})\s?{_MONTH_RE}\.?\s?(?P<year>\d{{2}}(?:\d{{2}})?)(?!\d)",
)
# Nov. 15, 1940 / Nov 15 1940 / Nov.15,1940
_LONG = re.compile(
    rf"(?<![A-Za-z]){_MONTH_RE}\.?\s?(?P<day>{_DAY_DIGITS}{{1,2}})(?:,\s?|\s)(?P<year>(?:19)?\d{{2}})(?!\d)",
)

_FIX = str.maketrans({"l": "1", "I": "1", "|": "1", "O": "0", "S": "5"})


@dataclass(frozen=True)
class DateMatch:
    value: date
    start: int
    end: int


def _to_date(day_s: str, mon_s: str, year_s: str) -> date | None:
    try:
        day = int(day_s.translate(_FIX))
    except ValueError:
        return None
    month = _MONTHS[mon_s[:3].lower().replace("0", "o")]
    year = int(year_s)
    if year < 100:
        year += 1900
    if not 1870 <= year <= 1999:
        return None
    if not 1 <= day <= calendar.monthrange(year, month)[1]:
        return None
    return date(year, month, day)


def find_dates(text: str) -> list[DateMatch]:
    """Every date in ``text``, in order of appearance."""
    found: list[DateMatch] = []
    for pattern in (_COMPACT, _LONG):
        for m in pattern.finditer(text):
            if any(m.start() < d.end and m.end() > d.start for d in found):
                continue
            value = _to_date(m.group("day"), m.group("mon"), m.group("year"))
            if value is not None:
                found.append(DateMatch(value, m.start(), m.end()))
    found.sort(key=lambda d: d.start)
    return found


def parse_date(text: str) -> date | None:
    dates = find_dates(text)
    return dates[0].value if dates else None


def add_years(d: date, years: int) -> date:
    """``d`` plus whole years; 29 February maps to 1 March in non-leap years."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return date(d.year + years, 3, 1)


def format_date(d: date | None) -> str:
    """``15 November 1940`` (no leading zero, no locale dependence)."""
    if d is None:
        return "unknown date"
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"
