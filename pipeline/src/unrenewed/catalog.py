"""The list of catalog volumes to process.

Volumes are described in a TOML file (``catalog/volumes.toml``)::

    [[volume]]
    id = "cce-1965-music-1"
    title = "Catalog of Copyright Entries, Third Series, 1965, Music, January–June"
    year = 1965
    half = 1
    series = "third"
    source = "archive.org"
    archive_id = "<Internet Archive identifier>"
    default_section = "registrations"
    # Optional: page ranges that override running-head detection
    sections = [{ kind = "renewals", pages = "1201-1340" }]

``unrenewed discover`` fills this file from the Internet Archive's
``copyrightrecords`` collection so that identifiers never have to be typed by
hand; review the result before ingesting.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from unrenewed.models import Section
from unrenewed.verdict import RENEWAL_YEARS, SCOPE_YEARS

ARCHIVE_MANIFEST = "https://iiif.archive.org/iiif/3/{id}/manifest.json"
ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
SOURCES = ("archive.org", "iiif", "local", "demo")


@dataclass(frozen=True)
class SectionRange:
    kind: Section
    first: int
    last: int

    def contains(self, seq: int) -> bool:
        return self.first <= seq <= self.last


@dataclass
class Volume:
    id: str
    title: str
    year: int
    source: str
    half: int | None = None
    series: str | None = None
    archive_id: str | None = None
    manifest_url: str | None = None
    image_dir: str | None = None
    default_section: Section = Section.REGISTRATIONS
    sections: list[SectionRange] = field(default_factory=list)
    is_demo: bool = False

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,99}", self.id):
            raise ValueError(f"volume id {self.id!r}: use lower-case letters, digits, . _ -")
        if self.source not in SOURCES:
            raise ValueError(f"volume {self.id}: source must be one of {', '.join(SOURCES)}")
        if self.source == "archive.org" and not self.archive_id:
            raise ValueError(f"volume {self.id}: archive.org volumes need archive_id")
        if self.source == "iiif" and not self.manifest_url:
            raise ValueError(f"volume {self.id}: iiif volumes need manifest_url")
        if self.source == "local" and not self.image_dir:
            raise ValueError(f"volume {self.id}: local volumes need image_dir")

    @property
    def manifest(self) -> str | None:
        if self.manifest_url:
            return self.manifest_url
        if self.archive_id:
            return ARCHIVE_MANIFEST.format(id=self.archive_id)
        return None

    @property
    def half_label(self) -> str:
        return {1: "January–June", 2: "July–December"}.get(self.half or 0, "")

    def section_override(self, seq: int) -> Section | None:
        for rng in self.sections:
            if rng.contains(seq):
                return rng.kind
        return None


def _parse_pages(spec: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", spec)
    if not m:
        raise ValueError(f"bad page range {spec!r}; use e.g. '1201-1340'")
    first = int(m.group(1))
    return first, int(m.group(2) or first)


def volume_from_dict(data: dict[str, Any]) -> Volume:
    sections = []
    for s in data.get("sections", []):
        first, last = _parse_pages(str(s["pages"]))
        sections.append(SectionRange(Section(s["kind"]), first, last))
    return Volume(
        id=str(data["id"]),
        title=str(data["title"]),
        year=int(data["year"]),
        source=str(data.get("source", "archive.org")),
        half=int(data["half"]) if data.get("half") else None,
        series=data.get("series"),
        archive_id=data.get("archive_id"),
        manifest_url=data.get("manifest_url"),
        image_dir=data.get("image_dir"),
        default_section=Section(data.get("default_section", "registrations")),
        sections=sections,
        is_demo=bool(data.get("is_demo", False)),
    )


def load_catalog(path: Path) -> list[Volume]:
    if not path.exists():
        return []
    data = tomllib.loads(path.read_text("utf-8"))
    volumes = [volume_from_dict(v) for v in data.get("volume", [])]
    seen: set[str] = set()
    for v in volumes:
        if v.id in seen:
            raise ValueError(f"duplicate volume id {v.id!r} in {path}")
        seen.add(v.id)
    return volumes


def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump_catalog(volumes: list[Volume], header: str = "") -> str:
    out = [header.rstrip() + "\n"] if header else []
    for v in volumes:
        out.append("[[volume]]")
        out.append(f"id = {_toml_str(v.id)}")
        out.append(f"title = {_toml_str(v.title)}")
        out.append(f"year = {v.year}")
        if v.half:
            out.append(f"half = {v.half}")
        if v.series:
            out.append(f"series = {_toml_str(v.series)}")
        out.append(f"source = {_toml_str(v.source)}")
        for key in ("archive_id", "manifest_url", "image_dir"):
            value = getattr(v, key)
            if value:
                out.append(f"{key} = {_toml_str(value)}")
        out.append(f"default_section = {_toml_str(v.default_section.value)}")
        if v.sections:
            parts = ", ".join(
                f'{{ kind = "{s.kind.value}", pages = "{s.first}-{s.last}" }}' for s in v.sections
            )
            out.append(f"sections = [{parts}]")
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ discovery

_MUSIC = re.compile(r"\bmusic(al compositions)?\b", re.IGNORECASE)
_YEAR = re.compile(r"\b(19[2-7]\d)\b")
_FIRST_HALF = re.compile(r"\bjan(uary)?\b.{0,6}\bjun(e)?\b", re.IGNORECASE)
_SECOND_HALF = re.compile(r"\bjul(y)?\b.{0,6}\bdec(ember)?\b", re.IGNORECASE)
_THIRD = re.compile(r"\b(3d|3rd|third)\s+ser", re.IGNORECASE)
_NEW = re.compile(r"\bnew\s+ser", re.IGNORECASE)


@dataclass(frozen=True)
class Classified:
    year: int
    half: int | None
    series: str | None
    wanted_for: tuple[str, ...]  # "registrations" and/or "renewals"


def classify_title(title: str) -> Classified | None:
    """Recognise a CCE music volume from its Internet Archive title."""
    if not _MUSIC.search(title):
        return None
    years = [int(y) for y in _YEAR.findall(title)]
    if not years:
        return None
    year = years[0]
    half = 1 if _FIRST_HALF.search(title) else 2 if _SECOND_HALF.search(title) else None
    series = "third" if _THIRD.search(title) else "new" if _NEW.search(title) else None
    wanted = []
    if year in SCOPE_YEARS:
        wanted.append("registrations")
    if year in RENEWAL_YEARS:
        wanted.append("renewals")
    if not wanted:
        return None
    return Classified(year, half, series, tuple(wanted))


def volumes_from_search(docs: list[dict[str, Any]]) -> list[Volume]:
    """Turn Internet Archive search results into catalog entries."""
    volumes: dict[str, Volume] = {}
    for doc in docs:
        ident = str(doc.get("identifier", ""))
        raw_title = doc.get("title", "")
        title = " ".join(raw_title) if isinstance(raw_title, list) else str(raw_title)
        info = classify_title(title)
        if not ident or info is None:
            continue
        vid = f"cce-{info.year}-music" + (f"-{info.half}" if info.half else "")
        base, n = vid, 2
        while vid in volumes:
            vid = f"{base}-{n}"
            n += 1
        volumes[vid] = Volume(
            id=vid,
            title=title.strip(),
            year=info.year,
            half=info.half,
            series=info.series,
            source="archive.org",
            archive_id=ident,
            # Third Series volumes from 1958 hold renewals in a section of their own; it
            # is detected from running heads, or set with `sections` after review.
            default_section=Section.REGISTRATIONS,
        )
    return sorted(volumes.values(), key=lambda v: (v.year, v.half or 0, v.id))


def discover(client: Any, rows: int = 1000) -> list[Volume]:  # pragma: no cover - network
    """Query the Internet Archive for CCE music volumes (needs network access)."""
    params: dict[str, str | int | list[str]] = {
        "q": 'collection:(copyrightrecords) AND title:(music OR "musical compositions")',
        "fl[]": ["identifier", "title", "year", "volume"],
        "rows": rows,
        "output": "json",
    }
    resp = client.get(ARCHIVE_SEARCH, params=params)
    resp.raise_for_status()
    docs = resp.json().get("response", {}).get("docs", [])
    return volumes_from_search(docs)
