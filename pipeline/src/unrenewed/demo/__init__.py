"""Synthetic demo volumes.

``unrenewed demo`` renders invented catalog pages in the typographic style of
the real Catalog of Copyright Entries, then runs them through the same OCR,
layout, parsing and linking steps as real scans. It gives a working website in
a minute, without network access, and is the end-to-end test of the pipeline.

Every record is invented, every page carries a "synthetic demo" notice, and
demo volumes are flagged in the database so the website labels them.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from unrenewed.catalog import Volume
from unrenewed.demo.data import CITIES, FIRST, FOREIGN_PUBLISHERS, LAST, PUBLISHERS, TITLES
from unrenewed.models import Section

SEED = 1931
NOTICE = "SYNTHETIC DEMO PAGE: invented records for testing Unrenewed. Not a page of the Catalog of Copyright Entries."  # noqa: E501
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "June", "July", "Aug", "Sept", "Oct", "Nov", "Dec"]
_LONG_CLASS = {"EP": "E pub.", "EU": "E unp.", "EF": "E for."}
_LONG_MONTHS = [
    "Jan.",
    "Feb.",
    "Mar.",
    "Apr.",
    "May",
    "June",
    "July",
    "Aug.",
    "Sept.",
    "Oct.",
    "Nov.",
    "Dec.",
]


def compact_date(d: date) -> str:
    return f"{d.day}{_MONTHS[d.month - 1]}{d.year % 100:02d}"


def long_date(d: date) -> str:
    return f"{_LONG_MONTHS[d.month - 1]} {d.day}, {d.year}"


@dataclass
class Person:
    first: str
    last: str

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"


@dataclass
class DemoWork:
    title: str
    words: Person | None
    music: list[Person]
    arranger: Person | None
    publisher: str
    pub_date: date
    reg_class: str  # EP, EU, EF
    reg_number: int
    note: str = ""
    renewal_date: date | None = None
    renewal_number: int | None = None
    renewal_claimants: list[tuple[str, str]] = field(default_factory=list)
    cited_number: int | None = None  # number printed in the renewal (misprints happen)
    in_registration_volume: bool = True

    @property
    def regnum(self) -> str:
        return f"{self.reg_class}{self.reg_number}"

    def credits(self) -> str:
        if self.words and self.music and self.words == self.music[0] and len(self.music) == 1:
            out = f"w & m {self.words.name}"
        else:
            parts = []
            if self.words:
                parts.append(f"w {self.words.name}")
            if self.music:
                parts.append("m " + " & ".join(p.name for p in self.music))
            out = ", ".join(parts)
        if self.arranger:
            out += f", arr. {self.arranger.name}"
        return out

    def heading(self, new_series: bool) -> str:
        title = self.title + (f" ({self.note})" if self.note else "")
        return title[:1].upper() + title[1:].lower() if new_series else title.upper()

    def claimant(self) -> str:
        if self.reg_class == "EU":
            first = self.music[0] if self.music else self.words
            return first.name if first else self.publisher
        return self.publisher

    def registration_text(self, new_series: bool) -> str:
        head = f"{self.heading(new_series)}; {self.credits()}."
        if new_series:
            return (
                f"{head} © {long_date(self.pub_date)}; {_LONG_CLASS[self.reg_class]} "
                f"{self.reg_number}; {self.claimant()}."
            )
        return f"{head} © {self.claimant()}; {compact_date(self.pub_date)}; {self.regnum}."

    def renewal_text(self) -> str:
        assert self.renewal_date is not None
        assert self.renewal_number is not None
        cited = self.cited_number or self.reg_number
        # Renewals of early works cite the original number in the old long form.
        cited_s = (
            f"{_LONG_CLASS[self.reg_class]} {cited}"
            if self.pub_date.year < 1935
            else f"{self.reg_class}{cited}"
        )
        claimants = ", ".join(f"{n} ({c})" for n, c in self.renewal_claimants)
        return (
            f"{self.heading(False)}; {self.credits()}. © {compact_date(self.pub_date)}; "
            f"{cited_s}. {claimants}; {compact_date(self.renewal_date)}; "
            f"R{self.renewal_number}."
        )

    def truth(self, kind: str, new_series: bool = False) -> dict[str, Any]:
        cited = self.cited_number or self.reg_number
        return {
            "kind": kind,
            "title": self.heading(new_series if kind == "registration" else False),
            "reg_number": f"{self.reg_class}{cited if kind == 'renewal' else self.reg_number}",
            "reg_date": self.pub_date.isoformat(),
            "renewal_number": f"R{self.renewal_number}" if kind == "renewal" else None,
            "renewal_date": self.renewal_date.isoformat()
            if kind == "renewal" and self.renewal_date
            else None,
        }


class _Gen:
    def __init__(self, seed: int = SEED) -> None:
        self.rng = random.Random(seed)
        self.titles = list(TITLES)
        self.rng.shuffle(self.titles)

    def person(self) -> Person:
        return Person(self.rng.choice(FIRST), self.rng.choice(LAST))

    def title(self) -> str:
        return self.titles.pop()

    def day_in(self, year: int) -> date:
        return date(year, 1, 1) + timedelta(days=self.rng.randrange(365))

    def work(self, year: int, number: int, reg_class: str = "EP") -> DemoWork:
        lyricist = self.person()
        composers = [self.person()]
        roll = self.rng.random()
        if roll < 0.25:
            composers = [lyricist]
        elif roll < 0.4:
            composers.append(self.person())
        publisher = (
            self.rng.choice(FOREIGN_PUBLISHERS)
            if reg_class == "EF"
            else self.rng.choice(PUBLISHERS)
        )
        if reg_class == "EP" and year < 1947:
            publisher = f"{publisher}, {self.rng.choice(CITIES)}"
        return DemoWork(
            self.title(), lyricist, composers, None, publisher, self.day_in(year), reg_class, number
        )

    def renew(self, w: DemoWork, number: int) -> None:
        start = date(w.pub_date.year + 27, w.pub_date.month, min(w.pub_date.day, 28))
        w.renewal_date = start + timedelta(days=self.rng.randrange(20, 340))
        w.renewal_number = number
        people = [w.words, *w.music]
        author = self.rng.choice([p for p in people if p])
        options = [
            [(author.name, "A")],
            [(author.name, "A"), (w.publisher.split(",")[0], "PWH")],
            [(f"{self.rng.choice(FIRST)} {author.last}", "W")],
            [(f"{self.rng.choice(FIRST)} {author.last}", "C"), (author.name, "A")],
        ]
        w.renewal_claimants = self.rng.choice(options)


def _build_works() -> dict[str, list[DemoWork]]:
    g = _Gen()
    works: dict[int, list[DemoWork]] = {}
    counts = {1931: 12, 1938: 30, 1939: 14, 1949: 6}
    bases = {1931: 41200, 1938: 158400, 1939: 183100, 1949: 371500}
    for year, n in counts.items():
        number = bases[year]
        works[year] = []
        for _ in range(n):
            number += g.rng.randrange(17, 93)
            works[year].append(g.work(year, number))

    w38 = works[1938]
    # Special cases that show each kind of verdict.
    w38[0] = g.work(1938, 12873, "EF")  # published abroad → probably restored
    w38[1] = g.work(1938, 9431, "EU")  # registered unpublished
    w38[1].music = [w38[1].words] if w38[1].words else w38[1].music
    w38[2].arranger = g.person()  # an arrangement
    w38[3].note = "from the film Riverside Rhapsody"
    near_miss = w38[4]  # unrenewed, but a similar title was renewed
    misprint = w38[5]  # renewal cites a misprinted number

    ren_base = {1958: 204000, 1959: 231000, 1965: 352000, 1966: 379000, 1967: 401000}
    counter = dict.fromkeys(ren_base, 0)

    def next_r(y: int) -> int:
        counter[y] += 1
        return ren_base[y] + counter[y] * g.rng.randrange(40, 160)

    renewed: list[DemoWork] = []
    for year, chance in ((1931, 0.45), (1938, 0.3), (1939, 0.3)):
        for i, w in enumerate(works[year]):
            if year == 1938 and i in (0, 1, 2, 4):
                continue
            if (year == 1938 and i in (3, 5)) or g.rng.random() < chance:
                g.renew(w, 0)
                renewed.append(w)
    misprint.cited_number = int(
        str(misprint.reg_number)[:-2] + str(misprint.reg_number)[-1] + str(misprint.reg_number)[-2]
    )
    if misprint.cited_number == misprint.reg_number:
        misprint.cited_number += 9

    # Renewals of works whose registrations are not in the demo volumes.
    orphan = g.work(1938, near_miss.reg_number + 611)
    orphan.title = near_miss.title + " No. 2"
    orphan.pub_date = near_miss.pub_date + timedelta(days=12)
    orphan.in_registration_volume = False
    g.renew(orphan, 0)
    renewed.append(orphan)
    for year in (1931, 1939):
        extra = g.work(year, bases[year] + 9000)
        extra.in_registration_volume = False
        g.renew(extra, 0)
        renewed.append(extra)

    by_renewal_year: dict[int, list[DemoWork]] = {y: [] for y in ren_base}
    for w in sorted(renewed, key=lambda w: w.renewal_date or date.min):
        assert w.renewal_date is not None
        y = w.renewal_date.year
        if y not in by_renewal_year:  # keep renewals inside the demo volumes
            y = max(k for k in by_renewal_year if k <= y)
        w.renewal_number = next_r(y)
        by_renewal_year[y].append(w)

    out: dict[str, list[DemoWork]] = {}
    for year, ws in works.items():
        out[f"demo-{year}-registrations"] = sorted(ws, key=lambda w: w.title)
    for year, ws in by_renewal_year.items():
        out[f"demo-{year}-renewals"] = sorted(ws, key=lambda w: w.title)
    return out


# ------------------------------------------------------------------ rendering

PAGE_W, PAGE_H = 1700, 2200
MARGIN_X, TOP, BOTTOM = 120, 175, 2060
GUTTER = 70
FONT_SIZE, LINE_H, INDENT = 26, 33, 34
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/Library/Fonts/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "C:/Windows/Fonts/times.ttf",
]


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        candidate = path.replace("Regular", "Bold") if bold else path
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


def _wrap(text: str, font: Any, first_w: int, rest_w: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        limit = first_w if not lines else rest_w
        if current and font.getlength(trial) > limit:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


def render_pages(
    texts: list[str], header: str, first_page_no: int, out_dir: Path, seed: int = SEED
) -> list[Path]:
    """Lay out entries in two columns with hanging indents; return image paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    font = _font(FONT_SIZE)
    head_font = _font(24, bold=True)
    small = _font(17)
    col_w = (PAGE_W - 2 * MARGIN_X - GUTTER) // 2
    rng = random.Random(seed)

    wrapped = [_wrap(t, font, col_w, col_w - INDENT) for t in texts]
    pages: list[list[tuple[int, int, str]]] = [[]]  # (x, y, text) per page
    col, y = 0, TOP
    for lines in wrapped:
        for i, line in enumerate(lines):
            if y + LINE_H > BOTTOM:
                col += 1
                y = TOP
                if col == 2:
                    pages.append([])
                    col = 0
            x = MARGIN_X + col * (col_w + GUTTER) + (INDENT if i else 0)
            pages[-1].append((x, y, line))
            y += LINE_H
        y += 4

    paths = []
    for n, items in enumerate(pages):
        page_no = first_page_no + n
        img = Image.new("RGB", (PAGE_W, PAGE_H), (244, 239, 227))
        draw = ImageDraw.Draw(img)
        ink = (36, 32, 30)
        if page_no % 2:
            draw.text((PAGE_W - MARGIN_X, 96), str(page_no), font=head_font, fill=ink, anchor="ra")
            draw.text((MARGIN_X, 96), header, font=head_font, fill=ink)
        else:
            draw.text((MARGIN_X, 96), str(page_no), font=head_font, fill=ink)
            draw.text((PAGE_W - MARGIN_X, 96), header, font=head_font, fill=ink, anchor="ra")
        draw.line([(MARGIN_X, 140), (PAGE_W - MARGIN_X, 140)], fill=ink, width=2)
        for x, y, line in items:
            draw.text((x, y), line, font=font, fill=ink)
        draw.text((PAGE_W // 2, PAGE_H - 70), NOTICE, font=small, fill=(150, 60, 50), anchor="ma")
        noise = Image.frombytes("L", (PAGE_W, PAGE_H), rng.randbytes(PAGE_W * PAGE_H)).convert(
            "RGB"
        )
        img = Image.blend(img, noise, 0.06)
        img = img.rotate(
            rng.uniform(-0.25, 0.25), fillcolor=(244, 239, 227), resample=Image.Resampling.BICUBIC
        )
        path = out_dir / f"page-{page_no:04d}.jpg"
        img.save(path, quality=88)
        paths.append(path)
    return paths


def build_demo(workdir: Path) -> list[Volume]:
    """Render all demo volumes into ``<workdir>/demo`` and return their catalog entries."""
    volumes: list[Volume] = []
    page_no = 101
    for vid, works in _build_works().items():
        year = int(vid.split("-")[1])
        is_renewal = vid.endswith("renewals")
        new_series = not is_renewal and year < 1935
        if is_renewal:
            texts = [w.renewal_text() for w in works]
            truth = [w.truth("renewal") for w in works]
            header = f"MUSIC: RENEWAL REGISTRATIONS, {year} (DEMO)"
            title = f"Demo volume: renewal registrations, {year} (synthetic)"
            section = Section.RENEWALS
        else:
            shown = [w for w in works if w.in_registration_volume]
            texts = [w.registration_text(new_series) for w in shown]
            truth = [w.truth("registration", new_series) for w in shown]
            header = f"MUSICAL COMPOSITIONS, {year} (DEMO)"
            title = f"Demo volume: musical compositions registered in {year} (synthetic)"
            section = Section.REGISTRATIONS
        folder = workdir / "demo" / vid
        for old in folder.glob("page-*.jpg"):
            old.unlink()
        paths = render_pages(texts, header, page_no, folder, seed=SEED + year)
        page_no += len(paths) + 7
        (folder / "truth.jsonl").write_text("".join(json.dumps(t) + "\n" for t in truth), "utf-8")
        volumes.append(
            Volume(
                id=vid,
                title=title,
                year=year,
                source="demo",
                series="demo",
                image_dir=str(Path("demo") / vid),
                default_section=section,
                is_demo=True,
            )
        )
    return volumes
