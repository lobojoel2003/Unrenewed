"""Link renewal entries to the registrations they renew.

A renewal entry cites the original registration number (``EP89964``) and date,
so most links are exact. When OCR has damaged the number, a renewal is linked
by title and date instead, with a lower score; weak matches are left unlinked
and shown to readers as possible matches to compare by eye.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from rapidfuzz import fuzz

from unrenewed.text import title_key


@dataclass(frozen=True)
class EntryRef:
    id: int
    title: str | None
    reg_number: str | None  # registration: own number; renewal: number it cites
    reg_date: date | None

    @property
    def key(self) -> str:
        return title_key(self.title)


@dataclass(frozen=True)
class Link:
    registration_id: int
    renewal_id: int
    method: str  # "number", "number+title", "title+date", "title"
    score: float


def title_similarity(a: str | None, b: str | None) -> float:
    """0–1 similarity of two titles, tolerant of word order and OCR noise."""
    ka, kb = title_key(a), title_key(b)
    if not ka or not kb:
        return 0.0
    return max(fuzz.ratio(ka, kb), fuzz.token_sort_ratio(ka, kb)) / 100.0


def link_entries(registrations: list[EntryRef], renewals: list[EntryRef]) -> list[Link]:
    by_number: dict[str, list[EntryRef]] = defaultdict(list)
    by_date: dict[date, list[EntryRef]] = defaultdict(list)
    by_year: dict[int, list[EntryRef]] = defaultdict(list)
    for reg in registrations:
        if reg.reg_number:
            by_number[reg.reg_number].append(reg)
        if reg.reg_date:
            by_date[reg.reg_date].append(reg)
            by_year[reg.reg_date.year].append(reg)

    links: list[Link] = []
    for ren in renewals:
        strong = False
        for reg in by_number.get(ren.reg_number or "", []):
            sim = title_similarity(reg.title, ren.title)
            same_date = reg.reg_date is not None and reg.reg_date == ren.reg_date
            same_year = bool(
                reg.reg_date and ren.reg_date and reg.reg_date.year == ren.reg_date.year
            )
            if sim >= 0.8 or (same_date and sim >= 0.5):
                score = 1.0
            elif same_year and sim >= 0.5:
                score = 0.9
            else:
                # The number matches but the title does not: a misprint or OCR error in
                # one of them. Keep a weak link for a human to judge, never a verdict.
                score = round(0.3 + 0.4 * sim, 3)
            links.append(Link(reg.id, ren.id, "number", score))
            strong = strong or score >= 0.85
        if strong or not ren.reg_date:
            continue
        best: tuple[float, EntryRef, str] | None = None
        for reg in by_date.get(ren.reg_date, []):
            sim = title_similarity(reg.title, ren.title)
            if sim >= 0.8 and (best is None or sim > best[0]):
                best = (sim, reg, "title+date")
        if best is None:
            for reg in by_year.get(ren.reg_date.year, []):
                sim = title_similarity(reg.title, ren.title)
                if sim >= 0.95 and (best is None or sim > best[0]):
                    best = (sim * 0.88, reg, "title")
        if best is not None:
            score, reg, method = best
            links.append(Link(reg.id, ren.id, method, round(score, 3)))
    return links
