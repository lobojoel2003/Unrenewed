"""Turn one catalog volume into page and entry records.

For each page: fetch the image (or use a local file), run OCR (cached as JSON),
analyse the layout, then assemble and parse entries for the whole volume. The
result is written to ``<workdir>/<volume>/pages.jsonl`` and ``entries.jsonl``,
which ``unrenewed load`` puts into PostgreSQL. Keeping this step free of the
database makes runs reproducible and the intermediate files easy to review.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from unrenewed.assemble import assemble
from unrenewed.catalog import Volume
from unrenewed.iiif import Canvas, download_canvas, fetch_manifest, http_client, local_canvases
from unrenewed.layout import LayoutConfig, PageLayout, analyze_page
from unrenewed.models import EntryKind, PageOcr, Section
from unrenewed.ocr import OcrEngine
from unrenewed.parse import parse_entry

Progress = Callable[[str], None]

#: Entries below this parse completeness, with mean OCR confidence below
#: ``LOW_OCR``, or with any word below ``LOW_WORD``, go to the proofreading queue.
LOW_PARSE = 0.99
LOW_OCR = 80.0
LOW_WORD = 40.0


@dataclass
class PageRecord:
    seq: int
    label: str | None
    section: str
    width: int
    height: int
    image_service: str | None
    image_path: str | None
    ocr_conf: float

    def to_json(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class EntryRecord:
    ordinal: int
    entry_key: str
    kind: str
    boxes: list[dict[str, int]]
    ocr_text: str
    ocr_conf: float
    parsed: dict[str, Any]
    parse_conf: float
    needs_review: bool
    issues: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class IngestResult:
    volume: Volume
    pages: list[PageRecord]
    entries: list[EntryRecord]
    engine: str

    @property
    def stats(self) -> dict[str, int]:
        return {
            "pages": len(self.pages),
            "registrations": sum(e.kind == "registration" for e in self.entries),
            "renewals": sum(e.kind == "renewal" for e in self.entries),
            "needs_review": sum(e.needs_review for e in self.entries),
        }


def _canvases(volume: Volume, workdir: Path) -> list[Canvas]:
    if volume.source in ("local", "demo"):
        assert volume.image_dir is not None
        folder = Path(volume.image_dir)
        if not folder.is_absolute():
            folder = workdir / folder
        return local_canvases(folder)
    manifest = volume.manifest
    assert manifest is not None
    with http_client() as client:
        return fetch_manifest(client, manifest)


def _page_image(volume: Volume, canvas: Canvas, workdir: Path) -> tuple[Path, str | None]:
    """Local image to OCR, and the path the website serves it from (if local)."""
    if volume.source in ("local", "demo"):
        assert canvas.image_url is not None
        src = Path(canvas.image_url)
        rel = Path("images") / volume.id / f"{canvas.seq:04d}{src.suffix.lower()}"
        dest = workdir / rel
        if src.resolve() != dest.resolve():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        return dest, rel.as_posix()
    dest = workdir / volume.id / "scans" / f"{canvas.seq:04d}.jpg"
    with http_client() as client:
        download_canvas(client, canvas, dest)
    return dest, None


def _ocr_page(engine: OcrEngine, image: Path, cache: Path, canvas: Canvas) -> PageOcr:
    if cache.exists():
        ocr = PageOcr.from_json(json.loads(cache.read_text("utf-8")))
    else:
        ocr = engine.recognize(image)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(ocr.to_json()), "utf-8")
    # Boxes are stored in canvas coordinates so they line up with the IIIF image.
    if canvas.width and ocr.width and canvas.width != ocr.width:
        factor = canvas.width / ocr.width
        ocr = PageOcr(
            canvas.width, canvas.height, [w.scaled(factor) for w in ocr.words], ocr.engine
        )
    return ocr


def _select(canvases: list[Canvas], pages: tuple[int, int] | None) -> list[Canvas]:
    if pages is None:
        return canvases
    first, last = pages
    return [c for c in canvases if first <= c.seq <= last]


def ingest_volume(
    volume: Volume,
    workdir: Path,
    engine: OcrEngine,
    pages: tuple[int, int] | None = None,
    progress: Progress | None = None,
    layout: LayoutConfig | None = None,
) -> IngestResult:
    say = progress or (lambda _msg: None)
    canvases = _select(_canvases(volume, workdir), pages)
    say(f"{volume.id}: {len(canvases)} pages")
    layouts: list[PageLayout] = []
    page_records: list[PageRecord] = []
    for raw_canvas in canvases:
        image, rel = _page_image(volume, raw_canvas, workdir)
        canvas = raw_canvas
        if not canvas.width:
            with Image.open(image) as img:
                canvas = Canvas(
                    canvas.seq, canvas.label, *img.size, canvas.service, canvas.image_url
                )
        cache = workdir / volume.id / "ocr" / f"{canvas.seq:04d}.{engine.name}.json"
        ocr = _ocr_page(engine, image, cache, canvas)
        page = analyze_page(ocr, canvas.seq, layout)
        layouts.append(page)
        page_records.append(
            PageRecord(
                seq=canvas.seq,
                label=page.label or canvas.label,
                section=volume.default_section.value,
                width=canvas.width or ocr.width,
                height=canvas.height or ocr.height,
                image_service=canvas.service,
                image_path=rel,
                ocr_conf=round(ocr.mean_conf, 1),
            )
        )
        say(f"  page {canvas.seq}: {len(page.blocks)} blocks, OCR {ocr.mean_conf:.0f}%")

    blocks = assemble(volume, layouts)
    sections: dict[int, Section] = {}
    entries: list[EntryRecord] = []
    for block in blocks:
        sections.setdefault(block.boxes[0].seq, block.section)
        kind = EntryKind.for_section(block.section)
        if kind is None:
            continue
        parsed = parse_entry(block.text, kind)
        if "cross-reference" in parsed.issues:
            continue
        conf = block.mean_conf
        completeness = parsed.completeness
        entries.append(
            EntryRecord(
                ordinal=len(entries) + 1,
                entry_key=block.key,
                kind=kind.value,
                boxes=[b.to_json() for b in block.boxes],
                ocr_text=block.text,
                ocr_conf=round(conf, 1),
                parsed=parsed.to_json(),
                parse_conf=round(completeness, 3),
                needs_review=(
                    completeness < LOW_PARSE or conf < LOW_OCR or block.min_conf < LOW_WORD
                ),
                issues=list(parsed.issues),
            )
        )
    for rec in page_records:
        if rec.seq in sections:
            rec.section = sections[rec.seq].value
    return IngestResult(volume, page_records, entries, engine.name)


def write_result(result: IngestResult, workdir: Path) -> Path:
    out = workdir / result.volume.id
    out.mkdir(parents=True, exist_ok=True)
    (out / "pages.jsonl").write_text(
        "".join(json.dumps(p.to_json()) + "\n" for p in result.pages), "utf-8"
    )
    (out / "entries.jsonl").write_text(
        "".join(json.dumps(e.to_json(), ensure_ascii=False) + "\n" for e in result.entries),
        "utf-8",
    )
    meta = {"volume": result.volume.id, "engine": result.engine, **result.stats}
    (out / "summary.json").write_text(json.dumps(meta, indent=2) + "\n", "utf-8")
    return out


def _jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def read_result(volume: Volume, workdir: Path) -> IngestResult:
    folder = workdir / volume.id
    if not (folder / "entries.jsonl").exists():
        raise FileNotFoundError(f"{folder}/entries.jsonl not found: run `unrenewed ingest` first")
    summary = json.loads((folder / "summary.json").read_text("utf-8"))
    pages = [PageRecord(**p) for p in _jsonl(folder / "pages.jsonl")]
    entries = [EntryRecord(**e) for e in _jsonl(folder / "entries.jsonl")]
    return IngestResult(volume, pages, entries, str(summary.get("engine", "unknown")))
