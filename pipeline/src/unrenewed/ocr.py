"""OCR engines.

Every engine produces a :class:`~unrenewed.models.PageOcr`: words with pixel
boxes and a confidence. Layout analysis works on those boxes, so engines are
interchangeable. Two engines ship:

* ``tesseract`` runs the Tesseract binary on a page image (TSV output).
* ``hocr`` reads existing hOCR, such as the per-volume OCR the Internet
  Archive publishes, so a volume can be parsed without re-running OCR.
"""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import Protocol

from PIL import Image

from unrenewed.models import PageOcr, Word


class OcrError(RuntimeError):
    pass


class OcrEngine(Protocol):
    name: str

    def recognize(self, image_path: Path) -> PageOcr: ...


class TesseractEngine:
    """Tesseract 4/5 via its command line, with word boxes from TSV output."""

    name = "tesseract"

    def __init__(self, lang: str = "eng", psm: int = 3, binary: str | None = None) -> None:
        self.lang = lang
        self.psm = psm
        found = binary or shutil.which("tesseract")
        if not found:
            raise OcrError(
                "tesseract is not installed. Install it (apt install tesseract-ocr, "
                "brew install tesseract) or use the Docker image."
            )
        self.binary = found

    def version(self) -> str:
        out = subprocess.run(
            [self.binary, "--version"], capture_output=True, text=True, check=False
        )
        first = (out.stdout or out.stderr).splitlines()
        return first[0] if first else "tesseract"

    def recognize(self, image_path: Path) -> PageOcr:
        with Image.open(image_path) as img:
            width, height = img.size
        cmd = [
            self.binary, str(image_path), "stdout",
            "-l", self.lang, "--psm", str(self.psm),
            "-c", "preserve_interword_spaces=1",
            "tsv",
        ]  # fmt: skip
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise OcrError(f"tesseract failed on {image_path}: {proc.stderr.strip()}")
        return PageOcr(width, height, parse_tesseract_tsv(proc.stdout), self.name)


def parse_tesseract_tsv(tsv: str) -> list[Word]:
    """Words (level 5 rows) from Tesseract's TSV output."""
    words: list[Word] = []
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        if row.get("level") != "5":
            continue
        text = (row.get("text") or "").strip()
        if not text:
            continue
        left, top = int(row["left"]), int(row["top"])
        words.append(
            Word(
                text,
                left,
                top,
                left + int(row["width"]),
                top + int(row["height"]),
                float(row["conf"]),
            )
        )
    return words


_BBOX = re.compile(r"bbox (\d+) (\d+) (\d+) (\d+)")
_WCONF = re.compile(r"x_wconf (\d+(?:\.\d+)?)")


class _HocrParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pages: list[PageOcr] = []
        self._word: list[str] | None = None
        self._word_box: tuple[int, int, int, int] | None = None
        self._word_conf = 100.0
        self._depth = 0
        self._word_depth = -1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._depth += 1
        a = {k: v or "" for k, v in attrs}
        classes = a.get("class", "").split()
        title = a.get("title", "")
        if "ocr_page" in classes:
            box = _BBOX.search(title)
            w, h = (int(box.group(3)), int(box.group(4))) if box else (0, 0)
            self.pages.append(PageOcr(w, h, [], "hocr"))
        elif "ocrx_word" in classes and self.pages:
            box = _BBOX.search(title)
            if box:
                self._word_box = (
                    int(box.group(1)),
                    int(box.group(2)),
                    int(box.group(3)),
                    int(box.group(4)),
                )
                conf = _WCONF.search(title)
                self._word_conf = float(conf.group(1)) if conf else 100.0
                self._word = []
                self._word_depth = self._depth

    def handle_endtag(self, tag: str) -> None:
        if self._word is not None and self._depth == self._word_depth:
            text = "".join(self._word).strip()
            if text and self._word_box:
                self.pages[-1].words.append(Word(text, *self._word_box, conf=self._word_conf))
            self._word = None
            self._word_depth = -1
        self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._word is not None:
            self._word.append(data)


def parse_hocr(html: str) -> list[PageOcr]:
    """Pages of words from an hOCR document (Tesseract, Internet Archive, …)."""
    parser = _HocrParser()
    parser.feed(html)
    parser.close()
    return parser.pages


class HocrEngine:
    """Reads ``<image>.hocr`` next to each page image instead of running OCR."""

    name = "hocr"

    def recognize(self, image_path: Path) -> PageOcr:
        hocr_path = image_path.with_suffix(".hocr")
        if not hocr_path.exists():
            raise OcrError(f"no hOCR file next to {image_path}")
        pages = parse_hocr(hocr_path.read_text("utf-8"))
        if not pages:
            raise OcrError(f"{hocr_path} has no ocr_page")
        page = pages[0]
        if not page.width:
            with Image.open(image_path) as img:
                page.width, page.height = img.size
        return page


def get_engine(name: str) -> OcrEngine:
    if name == "tesseract":
        return TesseractEngine()
    if name == "hocr":
        return HocrEngine()
    raise OcrError(f"unknown OCR engine {name!r} (choose tesseract or hocr)")
