"""Parse catalog entries into fields.

Registration entries (Third Series style; New Series spells dates out and
puts the claimant last)::

    ALONG THE TRAIL; w Ann Doe, m Ben Roe. © Lantern Music Co.; 15Nov38; EP89964.
    Along the trail; w Ann Doe, m Ben Roe. © Nov. 15, 1938; E pub. 89964;
        Lantern Music Co., New York.

Renewal entries cite the original registration, then the renewal claimant(s)
with the basis of their claim, the renewal date and the renewal number::

    ALONG THE TRAIL; w Ann Doe, m Ben Roe. © 15Nov38; EP89964. Ann Doe (A),
        Lantern Music Co. (PWH); 3Dec65; R374512.

The parser classifies spans (©, dates, registration numbers, relation codes)
rather than relying on fixed positions, so it tolerates the variations between
eras and the usual OCR damage. Anything it cannot read confidently is reported
in ``issues`` and sent to the proofreading queue.
"""

from __future__ import annotations

import re

from unrenewed.dates import DateMatch, find_dates
from unrenewed.models import Claimant, Credit, EntryKind, ParsedEntry
from unrenewed.regnum import RegNumberMatch, find_regnums
from unrenewed.text import clean_ocr_text

#: Basis of a renewal claim, as abbreviated in the catalog.
RELATION_CODES: dict[str, str] = {
    "A": "author",
    "W": "widow",
    "Wr": "widower",
    "C": "child",
    "E": "executor",
    "NK": "next of kin",
    "PWH": "proprietor of copyright in a work made for hire",
    "PCW": "proprietor of copyright in a composite work",
    "PPW": "proprietor of copyright in a posthumous work",
    "PCB": "proprietor of copyright in a work copyrighted by a corporate body",
}

# "©" and the shapes OCR turns it into.
_COPYRIGHT = re.compile(r"©|\(c\)|\(C\)|@|®|Ⓒ|ⓒ")
_SEE_ALSO = re.compile(r"\bSee\b")
_ROLE = re.compile(
    r"(?:^|(?<=[\s,;.]))"
    r"(?P<role>w\s?&\s?m|w\s+and\s+m|words\s+(?:and|&)\s+music(?:\s+by)?|words(?:\s+by)?"
    r"|lyrics?(?:\s+by)?|music(?:\s+by)?|arr(?:anged)?\.?(?:\s+by)?|by"
    r"|tr(?:anslated)?\.?(?:\s+by)?|w|m)"
    r"\s+(?=[A-Z])"
)
_ROLE_CANON = (
    (re.compile(r"^(w\s?&\s?m|w\s+and\s+m|words\s+(and|&)\s+music)"), "w&m"),
    (re.compile(r"^(w|words|lyrics?)\b"), "w"),
    (re.compile(r"^(m|music)\b"), "m"),
    (re.compile(r"^arr"), "arr"),
    (re.compile(r"^tr"), "tr"),
    (re.compile(r"^by"), "by"),
)
_CLAIMANT_CODE = re.compile(r"(?P<name>[^()]*?)\s*\((?P<code>[A-Z][A-Za-z]{0,3})\)")
_PAGES = re.compile(r"^\d+\s*p\.?$")
_TRIM = " .,;:"
_ABBREV_END = re.compile(
    r"(?:\b(?:Co|Corp|Inc|inc|Ltd|ltd|Bros|Jr|Sr|Mfg|Pub|Publ|Ass'n|St)|\b[A-Z])\.$"
)


def tidy(s: str) -> str:
    """Strip separators from both ends but keep a final abbreviation point (``Co.``)."""
    s = s.strip(" ,;:").lstrip(".").strip()
    while s.endswith(".") and not _ABBREV_END.search(s):
        s = s[:-1].rstrip(" ,;:")
    return s


def _canon_role(raw: str) -> str:
    raw = raw.lower().strip()
    for pattern, role in _ROLE_CANON:
        if pattern.match(raw):
            return role
    return "by"


def _split_names(segment: str) -> list[str]:
    parts = re.split(r"\s+(?:&|and)\s+", segment.strip(_TRIM))
    return [p.strip(_TRIM) for p in parts if p.strip(_TRIM)]


def parse_credits(text: str) -> list[Credit]:
    """``"w Ann Doe, m Ben Roe & Cy Poe"`` → three credits."""
    text = text.strip(_TRIM)
    markers = list(_ROLE.finditer(text))
    credits: list[Credit] = []
    if not markers:
        return [Credit("by", n) for n in _split_names(text)] if text else []
    for i, m in enumerate(markers):
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        role = _canon_role(m.group("role"))
        credits.extend(Credit(role, n) for n in _split_names(text[m.end() : end]))
    return credits


def _split_head(head: str) -> tuple[str, str]:
    """Split the part before © into title and credits."""
    head = head.strip().rstrip(_TRIM)
    semi = head.find(";")
    if semi > 0:
        return head[:semi].strip(_TRIM), head[semi + 1 :].strip(_TRIM)
    for m in _ROLE.finditer(head):
        before = head[: m.start()].rstrip()
        if before.endswith((".", ",")) and len(before) > 2:
            return before.strip(_TRIM), head[m.start() :].strip(_TRIM)
    return head.strip(_TRIM), ""


def _mask(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = "\x00"
    return "".join(chars)


def _free_segments(text: str, spans: list[tuple[int, int]]) -> list[str]:
    """``;``-separated pieces of ``text`` that are not dates or numbers."""
    masked = _mask(text, spans)
    out: list[str] = []
    for seg in masked.split(";"):
        cleaned = seg.replace("\x00", " ")
        cleaned = tidy(re.sub(r"\s+", " ", cleaned).strip(" ;,:©"))
        if len(re.sub(r"[^A-Za-z]", "", cleaned)) < 2 or _PAGES.match(cleaned):
            continue
        out.append(cleaned)
    return out


def parse_claimants(text: str) -> list[Claimant]:
    """``"Ann Doe (A), Lantern Music Co. (PWH)"`` → claimants with relation codes."""
    text = text.strip(" ,;:")
    claimants: list[Claimant] = []
    pos = 0
    for m in _CLAIMANT_CODE.finditer(text):
        name = tidy(m.group("name").strip(" ,;:&"))
        name = re.sub(r"^(?:&|and)\s+", "", name)
        if name:
            code = m.group("code")
            claimants.append(Claimant(name, code if code in RELATION_CODES else code.upper()))
        pos = m.end()
    rest = tidy(text[pos:].strip(" ,;:&"))
    if rest and re.search(r"[A-Za-z]{2}", rest):
        claimants.append(Claimant(rest, None))
    return claimants


def _first_after(items: list[DateMatch], pos: int) -> DateMatch | None:
    return next((d for d in items if d.start >= pos), None)


def parse_entry(raw: str, kind: EntryKind) -> ParsedEntry:
    text = clean_ocr_text(raw)
    entry = ParsedEntry(kind=kind, text=text)
    regs = find_regnums(text)
    e_regs = [r for r in regs if not r.value.is_renewal]
    r_regs = [r for r in regs if r.value.is_renewal]
    dates = find_dates(text)
    csign = _COPYRIGHT.search(text)

    if not regs and _SEE_ALSO.search(text):
        entry.issues.append("cross-reference")

    anchors = [csign.start()] if csign else []
    if not csign:
        anchors += [d.start for d in dates[:1]] + [r.start for r in regs[:1]]
        entry.issues.append("no © sign found")
    anchor = min(anchors) if anchors else len(text)

    title, credit_text = _split_head(text[:anchor])
    entry.title = title or None
    entry.credits = parse_credits(credit_text) if credit_text else []
    entry.is_arrangement = any(c.role == "arr" for c in entry.credits) or bool(
        re.search(r"\barr\.", text[:anchor])
    )

    tail_start = csign.end() if csign else anchor
    if kind is EntryKind.REGISTRATION:
        _registration_fields(entry, text, tail_start, dates, e_regs)
    else:
        _renewal_fields(entry, text, tail_start, dates, e_regs, r_regs)

    if not entry.title:
        entry.issues.append("no title")
    if not entry.reg_number:
        entry.issues.append("no registration number")
    if not entry.reg_date:
        entry.issues.append("no date")
    if kind is EntryKind.RENEWAL and not entry.renewal_number:
        entry.issues.append("no renewal number")
    return entry


def _registration_fields(
    entry: ParsedEntry,
    text: str,
    tail_start: int,
    dates: list[DateMatch],
    e_regs: list[RegNumberMatch],
) -> None:
    reg = next((r for r in reversed(e_regs) if r.start >= tail_start), None) or (
        e_regs[-1] if e_regs else None
    )
    entry.reg_number = str(reg.value) if reg else None
    date = _first_after(dates, tail_start) or (dates[0] if dates else None)
    entry.reg_date = date.value if date else None
    spans = [(d.start, d.end) for d in dates] + [(r.start, r.end) for r in e_regs]
    segments = _free_segments(
        text[tail_start:], [(a - tail_start, b - tail_start) for a, b in spans if a >= tail_start]
    )
    if segments:
        entry.claimants = [Claimant(segments[0], None)]


def _renewal_fields(
    entry: ParsedEntry,
    text: str,
    tail_start: int,
    dates: list[DateMatch],
    e_regs: list[RegNumberMatch],
    r_regs: list[RegNumberMatch],
) -> None:
    orig = next((r for r in e_regs if r.start >= tail_start), None) or (
        e_regs[0] if e_regs else None
    )
    renewal = r_regs[-1] if r_regs else None
    entry.reg_number = str(orig.value) if orig else None
    entry.renewal_number = str(renewal.value) if renewal else None

    orig_date = _first_after(dates, tail_start) or (dates[0] if dates else None)
    if (
        orig_date
        and renewal
        and orig_date.start > renewal.start
        and orig is not None
        and orig.start < renewal.start
    ):
        orig_date = None  # the only date is the renewal's
    entry.reg_date = orig_date.value if orig_date else None

    later = [d for d in dates if d is not orig_date and (orig is None or d.start > orig.start)]
    ren_date: DateMatch | None = None
    if later and renewal:
        ren_date = min(later, key=lambda d: abs(d.start - renewal.start))
    elif later:
        ren_date = later[-1]
    entry.renewal_date = ren_date.value if ren_date else None

    # Claimants sit between the original registration and the renewal date/number…
    start = orig.end if orig else (orig_date.end if orig_date else tail_start)
    stops = [m.start for m in (ren_date, renewal) if m is not None and m.start > start]
    region = text[start : min(stops)] if stops else text[start:]
    if not re.search(r"[A-Za-z]{2}", region) and renewal:
        # …or, in the older layout, after the renewal number and date.
        after = max(m.end for m in (ren_date, renewal) if m is not None)
        region = text[after:]
    entry.claimants = parse_claimants(region)
