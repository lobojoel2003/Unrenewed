"""Plain-language public-domain verdicts with the reasons behind them.

The rules, for US works first published (or registered unpublished) from 1931
to 1949:

* Copyright lasted 28 years from publication. It could be renewed for a second
  term, but only by filing in the 28th year. A renewal filed then appears in
  the catalog volumes for the 27th and 28th years after publication: a song
  published in 1938 is searched in the 1965 and 1966 volumes.
* Not renewed → the copyright ended after 28 years. The work is in the public
  domain, unless a later law brought it back (see foreign works below).
* Renewed → the copyright lasts 95 years from publication, so it ends on
  31 December of the 95th year and the work is free on 1 January after.
* Anything published 95 or more calendar years ago is in the public domain
  whatever its renewal status.
* Foreign works: on 1 January 1996 the Uruguay Round Agreements Act restored
  copyright in most works first published abroad that had fallen into the US
  public domain for lack of renewal. A song registered as published abroad
  (``EF``/``E for.``) is therefore probably still protected.

This module deliberately knows nothing about databases or OCR: it takes the
facts that were found, and returns a verdict. It is not legal advice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from unrenewed.dates import format_date

#: Renewal registrations this project reads (CCE music volumes 1958–1977).
RENEWAL_YEARS = range(1958, 1978)
#: Publication years whose renewals fall in those volumes.
SCOPE_YEARS = range(1931, 1950)
#: A link at or above this score counts as a found renewal.
LINK_THRESHOLD = 0.85
#: A similar-title renewal at or above this similarity needs a human look.
NEAR_MISS_THRESHOLD = 0.6


class Status(StrEnum):
    PUBLIC_DOMAIN = "public_domain"
    LIKELY_PUBLIC_DOMAIN = "likely_public_domain"
    CHECK = "check"
    LIKELY_RESTORED = "likely_restored"
    IN_COPYRIGHT = "in_copyright"
    OUT_OF_SCOPE = "out_of_scope"

    @property
    def label(self) -> str:
        return _STATUS_LABELS[self]

    @property
    def tone(self) -> str:
        """Colour family used by the website: free / maybe / protected / neutral."""
        return _STATUS_TONES[self]


_STATUS_LABELS = {
    Status.PUBLIC_DOMAIN: "Public domain",
    Status.LIKELY_PUBLIC_DOMAIN: "Likely public domain",
    Status.CHECK: "Needs a closer look",
    Status.LIKELY_RESTORED: "Probably restored (foreign work)",
    Status.IN_COPYRIGHT: "In copyright",
    Status.OUT_OF_SCOPE: "Outside this catalog",
}
_STATUS_TONES = {
    Status.PUBLIC_DOMAIN: "free",
    Status.LIKELY_PUBLIC_DOMAIN: "free",
    Status.CHECK: "maybe",
    Status.LIKELY_RESTORED: "protected",
    Status.IN_COPYRIGHT: "protected",
    Status.OUT_OF_SCOPE: "neutral",
}


@dataclass(frozen=True)
class RenewalFound:
    number: str
    date: date | None
    score: float = 1.0
    claimants: str = ""


@dataclass(frozen=True)
class NearMiss:
    title: str
    number: str | None
    date: date | None
    similarity: float
    entry_id: int | None = None


@dataclass(frozen=True)
class YearCoverage:
    """Whether the renewal volumes for one calendar year have been processed."""

    year: int
    processed: bool
    volumes: tuple[str, ...] = ()
    entries: int = 0


@dataclass
class WorkFacts:
    title: str
    term_start: date | None  # publication date, or registration date if unpublished
    reg_class: str | None = None  # EP, EU, EF
    registered: bool = True
    renewals: list[RenewalFound] = field(default_factory=list)
    coverage: list[YearCoverage] = field(default_factory=list)
    near_misses: list[NearMiss] = field(default_factory=list)
    is_arrangement: bool = False
    low_confidence: bool = False
    verified: bool = False
    text: str = ""


@dataclass(frozen=True)
class Warning:
    code: str
    title: str
    text: str


@dataclass
class Verdict:
    status: Status
    headline: str
    summary: str
    reasons: list[str] = field(default_factory=list)
    warnings: list[Warning] = field(default_factory=list)
    free_since: int | None = None  # year the work became free
    free_on: date | None = None  # future date the work becomes free

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "label": self.status.label,
            "headline": self.headline,
            "summary": self.summary,
            "reasons": self.reasons,
            "warnings": [{"code": w.code, "title": w.title, "text": w.text} for w in self.warnings],
            "free_since": self.free_since,
            "free_on": self.free_on.isoformat() if self.free_on else None,
        }


def expected_renewal_years(term_start: date) -> list[int]:
    """Catalog years in which a valid renewal would have been registered."""
    return [term_start.year + 27, term_start.year + 28]


def renewed_term_end(year: int) -> date:
    """First day of public domain for a renewed work published in ``year``."""
    return date(year + 96, 1, 1)


def _join_years(years: list[int]) -> str:
    if len(years) == 1:
        return str(years[0])
    return ", ".join(str(y) for y in years[:-1]) + f" and {years[-1]}"


def _how_registered(facts: WorkFacts) -> str:
    assert facts.term_start is not None
    y = facts.term_start.year
    if facts.reg_class == "EU":
        return f"Registered unpublished on {format_date(facts.term_start)}"
    if facts.reg_class == "EF":
        return f"Published {y} abroad, registered in the US"
    return f"Published {y} in the US, registered"


_FILM = re.compile(
    r"\b(film|photoplay|motion picture|picture|revue|musical comedy|operetta)\b", re.IGNORECASE
)
_COLLECTION = re.compile(r"\b(folio|collection|album|song book|songbook)\b", re.IGNORECASE)


def sound_recording_warning() -> Warning:
    return Warning(
        "sound-recordings",
        "Recordings are separate rights",
        "This verdict covers the song itself (music and words), not any recording of it. "
        "Under the Music Modernization Act (2018), US recordings first published 1923–1946 "
        "are protected for 100 years, 1947–1956 for 110 years, and those from 1957 to "
        "14 February 1972 until 15 February 2067. You can perform the song or make your own "
        "recording; copying or sampling an existing record needs its own clearance.",
    )


def arrangement_warning(facts: WorkFacts) -> Warning:
    if facts.is_arrangement:
        return Warning(
            "arrangement",
            "This entry is an arrangement",
            "The registration is for an arrangement. The arranger's version is what this record "
            "covers; the underlying song may have its own registration and renewal. Search for "
            "the original title before relying on this verdict.",
        )
    return Warning(
        "later-arrangements",
        "Later arrangements and editions",
        "Only the version registered here is covered. Later arrangements, editions, "
        "translations and new lyrics can carry their own copyright. Work from a copy "
        "published in or before the original year, or make your own arrangement.",
    )


def foreign_warning(facts: WorkFacts) -> Warning:
    y = facts.term_start.year if facts.term_start else None
    until = f" It would then last until the end of {y + 95}." if y else ""
    return Warning(
        "uraa-restoration",
        "Foreign works were restored in 1996",
        "On 1 January 1996 the Uruguay Round Agreements Act restored US copyright in works "
        "first published abroad by a non-US author that had lapsed for lack of renewal, if "
        "they were still protected in their home country." + until,
    )


def _context_warnings(facts: WorkFacts) -> list[Warning]:
    warnings: list[Warning] = []
    if _FILM.search(facts.text) or _FILM.search(facts.title):
        warnings.append(
            Warning(
                "film-or-show",
                "Songs from films and shows",
                "If the song was first published as part of a film, show or larger work, that "
                "work's own registration and renewal matter too. Check it as well.",
            )
        )
    if _COLLECTION.search(facts.text):
        warnings.append(
            Warning(
                "collection",
                "Songs in collections",
                "A renewal of a whole folio or collection (claimant code PCW) can cover the "
                "songs in it. Search for the collection's title as well.",
            )
        )
    if facts.low_confidence and not facts.verified:
        warnings.append(
            Warning(
                "ocr-confidence",
                "Machine-read text",
                "Parts of this entry were hard to read by OCR and nobody has checked it yet. "
                "Compare the fields with the scan, and suggest a correction if anything is off.",
            )
        )
    return warnings


def decide(facts: WorkFacts, as_of: date) -> Verdict:
    """Verdict for one registered work as of ``as_of``."""
    if facts.term_start is None:
        return Verdict(
            Status.CHECK,
            "Date not readable",
            "No publication or registration date could be read from this entry, so the "
            "renewal window cannot be worked out. Please check the scan.",
            reasons=["The date in the entry could not be read."],
            warnings=_context_warnings(facts),
        )

    y = facts.term_start.year
    pd_day = renewed_term_end(y)
    how = _how_registered(facts)
    years = expected_renewal_years(facts.term_start)
    years_text = _join_years(years)
    standard = [arrangement_warning(facts), sound_recording_warning(), *_context_warnings(facts)]

    if as_of >= pd_day:
        return Verdict(
            Status.PUBLIC_DOMAIN,
            "Public domain",
            f"{how}: every US copyright from {y} has expired, renewed or not "
            f"(the longest possible term, 95 years, ended on 31 December {y + 95}).",
            reasons=[
                f"First term began in {y}.",
                f"Even a renewed copyright from {y} ran only until the end of {y + 95}.",
            ],
            warnings=standard,
            free_since=y + 96,
        )

    if y >= 1964:
        return Verdict(
            Status.IN_COPYRIGHT,
            "In copyright (renewed automatically)",
            f"Works from {y} were renewed automatically by the Copyright Renewal Act of 1992. "
            f"It is protected until the end of {y + 95}.",
            reasons=["Renewal was automatic for works first published 1964–1977."],
            warnings=standard,
            free_on=pd_day,
        )

    if not set(years) <= set(RENEWAL_YEARS):
        where = (
            "the Copyright Office's online public catalog (renewals from 1978 on)"
            if years[-1] >= 1978
            else "the catalog's renewal volumes from before 1958, which this project "
            "does not cover yet"
        )
        return Verdict(
            Status.OUT_OF_SCOPE,
            "Outside this catalog",
            f"{how}. A renewal would have been filed in {years_text}; search {where}.",
            reasons=[f"Renewals for {y} works were filed in {years_text}."],
            warnings=standard,
            free_on=pd_day,
        )

    renewals = [r for r in facts.renewals if r.score >= LINK_THRESHOLD]
    if renewals:
        r = renewals[0]
        when = f" on {format_date(r.date)}" if r.date else ""
        by = f" by {r.claimants}" if r.claimants else ""
        verdict = Verdict(
            Status.IN_COPYRIGHT,
            f"In copyright until the end of {y + 95}",
            f"{how}, renewed{when} ({r.number}){by}. A renewed copyright lasts 95 years, so it "
            f"enters the public domain on 1 January {y + 96}.",
            reasons=[
                f"Renewal {r.number} found" + (f", filed {r.date.year}." if r.date else "."),
                f"Renewed {y} copyrights end on 31 December {y + 95}.",
            ],
            warnings=standard,
            free_on=pd_day,
        )
        if facts.reg_class == "EF":
            verdict.reasons.append("Registered as published abroad (EF).")
        return verdict

    if facts.reg_class == "EF":
        return Verdict(
            Status.LIKELY_RESTORED,
            "Probably still in copyright (restored in 1996)",
            f"{how}; no renewal found in the {years_text} volumes. Because it was first "
            f"published abroad, its US copyright was probably restored in 1996 and runs until "
            f"the end of {y + 95}.",
            reasons=[
                "Registered as a foreign publication (EF).",
                f"No renewal found in the {years_text} volumes.",
                "Restoration under the URAA did not require renewal.",
            ],
            warnings=[foreign_warning(facts), *standard],
            free_on=pd_day,
        )

    missing = [c.year for c in facts.coverage if not c.processed]
    if missing or not facts.coverage:
        todo = _join_years(missing or years)
        return Verdict(
            Status.CHECK,
            "Renewal volumes not processed yet",
            f"{how}. Its renewal would be in the {years_text} volumes, and {todo} "
            f"{'has' if len(missing) == 1 else 'have'} not been processed yet.",
            reasons=[f"Renewal volumes for {todo} are not in the database yet."],
            warnings=standard,
        )

    near = [n for n in facts.near_misses if n.similarity >= NEAR_MISS_THRESHOLD]
    if near:
        n = near[0]
        return Verdict(
            Status.CHECK,
            "Possible renewal: please compare",
            f"{how}. No renewal cites this registration, but a renewal of a similar title, "
            f"“{n.title}” ({n.number or 'number unreadable'}), appears in the {years_text} "
            "volumes. Compare the two scans before relying on this.",
            reasons=[
                f"No renewal with the same registration number in the {years_text} volumes.",
                f"Similar title “{n.title}” found ({round(n.similarity * 100)}% alike).",
            ],
            warnings=standard,
        )

    free_since = facts.term_start.year + 28
    if facts.low_confidence and not facts.verified:
        return Verdict(
            Status.CHECK,
            "Probably public domain: check the scan",
            f"{how}, no renewal found in the {years_text} volumes, but OCR of this entry is "
            "uncertain. If the scan confirms the date and title, it is likely public domain.",
            reasons=[
                f"No renewal found in the {years_text} volumes.",
                "Entry text has low OCR confidence and has not been proofread.",
            ],
            warnings=standard,
            free_since=free_since,
        )

    return Verdict(
        Status.LIKELY_PUBLIC_DOMAIN,
        "Likely public domain",
        f"{how}, no renewal found in the {years_text} volumes: likely public domain.",
        reasons=[
            f"Registered {'unpublished' if facts.reg_class == 'EU' else 'as published'} "
            f"in {y}; the first 28-year term ended in {free_since}.",
            f"Searched the renewal volumes for {years_text}: no renewal cites this "
            "registration and no similar title was found.",
            "Registered as first published in the US, so the 1996 restoration of foreign "
            "works does not apply."
            if facts.reg_class != "EU"
            else "Registered unpublished in the US. If the author was not a US national, check "
            "whether the 1996 restoration of foreign works applies.",
        ],
        warnings=standard,
        free_since=free_since,
    )
