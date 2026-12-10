"""Plain data structures passed between pipeline stages."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any


class Section(StrEnum):
    REGISTRATIONS = "registrations"
    RENEWALS = "renewals"
    OTHER = "other"


class EntryKind(StrEnum):
    REGISTRATION = "registration"
    RENEWAL = "renewal"

    @classmethod
    def for_section(cls, section: Section) -> EntryKind | None:
        if section is Section.REGISTRATIONS:
            return cls.REGISTRATION
        if section is Section.RENEWALS:
            return cls.RENEWAL
        return None


BBox = tuple[int, int, int, int]  # x0, y0, x1, y1 in page (canvas) pixels


@dataclass(frozen=True)
class Word:
    text: str
    x0: int
    y0: int
    x1: int
    y1: int
    conf: float = 100.0

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def height(self) -> int:
        return self.y1 - self.y0

    def scaled(self, factor: float) -> Word:
        return Word(
            self.text,
            round(self.x0 * factor),
            round(self.y0 * factor),
            round(self.x1 * factor),
            round(self.y1 * factor),
            self.conf,
        )


@dataclass
class PageOcr:
    """OCR output for one page: words with boxes in page pixel coordinates."""

    width: int
    height: int
    words: list[Word]
    engine: str

    @property
    def mean_conf(self) -> float:
        confs = [w.conf for w in self.words if w.conf >= 0]
        return sum(confs) / len(confs) if confs else 0.0

    def to_json(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "engine": self.engine,
            "words": [[w.text, w.x0, w.y0, w.x1, w.y1, round(w.conf, 1)] for w in self.words],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> PageOcr:
        return cls(
            width=int(data["width"]),
            height=int(data["height"]),
            engine=str(data.get("engine", "unknown")),
            words=[
                Word(str(t), int(a), int(b), int(c), int(d), float(e))
                for t, a, b, c, d, e in data["words"]
            ],
        )


@dataclass
class Line:
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def x0(self) -> int:
        return min(w.x0 for w in self.words)

    @property
    def x1(self) -> int:
        return max(w.x1 for w in self.words)

    @property
    def y0(self) -> int:
        return min(w.y0 for w in self.words)

    @property
    def y1(self) -> int:
        return max(w.y1 for w in self.words)

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def bbox(self) -> BBox:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass
class Box:
    """A rectangle on a specific page of a volume."""

    seq: int
    bbox: BBox

    def to_json(self) -> dict[str, Any]:
        x0, y0, x1, y1 = self.bbox
        return {"seq": self.seq, "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


@dataclass
class EntryBlock:
    """The lines of one catalog entry, possibly spanning columns or pages."""

    lines: list[Line]
    seq: int
    column: int
    boxes: list[Box] = field(default_factory=list)
    continuation: bool = False  # starts mid-entry (continues the previous block)
    section: Section = Section.REGISTRATIONS

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    @property
    def mean_conf(self) -> float:
        confs = [w.conf for line in self.lines for w in line.words if w.conf >= 0]
        return sum(confs) / len(confs) if confs else 0.0

    @property
    def min_conf(self) -> float:
        confs = [w.conf for line in self.lines for w in line.words if w.conf >= 0]
        return min(confs) if confs else 0.0

    @property
    def key(self) -> str:
        """Position-based identity that survives re-OCR of the same scan."""
        first = self.boxes[0]
        return f"{first.seq}:{self.column}:{first.bbox[1] // 25}"


@dataclass(frozen=True)
class Credit:
    role: str  # "w" words, "m" music, "w&m", "arr", "by", "tr" translation
    name: str


@dataclass(frozen=True)
class Claimant:
    name: str
    relation: str | None = None  # renewal basis code, e.g. "A", "PWH", "W"


@dataclass
class ParsedEntry:
    kind: EntryKind
    text: str
    title: str | None = None
    credits: list[Credit] = field(default_factory=list)
    claimants: list[Claimant] = field(default_factory=list)
    # Registrations: their own number and publication (or registration) date.
    # Renewals: the number and date of the original registration they renew.
    reg_number: str | None = None
    reg_date: date | None = None
    renewal_number: str | None = None
    renewal_date: date | None = None
    is_arrangement: bool = False
    issues: list[str] = field(default_factory=list)

    @property
    def reg_class(self) -> str | None:
        if not self.reg_number:
            return None
        return self.reg_number.rstrip("0123456789")

    @property
    def authors(self) -> str:
        return "; ".join(c.name for c in self.credits)

    @property
    def claimant_text(self) -> str:
        return "; ".join(
            f"{c.name} ({c.relation})" if c.relation else c.name for c in self.claimants
        )

    @property
    def completeness(self) -> float:
        """Share of the fields this kind of entry should have that were found."""
        wanted: list[object]
        if self.kind is EntryKind.REGISTRATION:
            wanted = [self.title, self.reg_number, self.reg_date, self.claimants]
        else:
            wanted = [
                self.title,
                self.reg_number,
                self.reg_date,
                self.renewal_number,
                self.renewal_date,
                self.claimants,
            ]
        return sum(1 for v in wanted if v) / len(wanted)

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind.value
        for key in ("reg_date", "renewal_date"):
            value = data[key]
            data[key] = value.isoformat() if value else None
        return data
