"""Page layout analysis: running heads, columns, lines and entry blocks.

Catalog pages are set in two or three columns. Each entry is a short
paragraph, usually with a hanging indent (first line flush, the rest indented),
sometimes with a first-line indent instead. The functions here work only from
word boxes, so they do not depend on the OCR engine's own segmentation.
"""

from __future__ import annotations

import itertools
import re
import statistics
from dataclasses import dataclass, field

from unrenewed.models import Box, EntryBlock, Line, PageOcr, Word
from unrenewed.regnum import find_regnums


@dataclass(frozen=True)
class LayoutConfig:
    header_frac: float = 0.06  # top band holding the running head
    footer_frac: float = 0.045  # bottom band (folio, printer's marks)
    min_gutter_frac: float = 0.015  # narrowest blank strip that separates columns
    min_column_frac: float = 0.18  # narrowest plausible column
    gap_factor: float = 0.9  # vertical gap (in line heights) that starts a new entry
    indent_chars: float = 1.2  # indentation (in character widths) that counts as indented


@dataclass
class Heading:
    text: str
    column: int


@dataclass
class PageLayout:
    seq: int
    width: int
    height: int
    header_text: str
    label: str | None
    columns: list[tuple[int, int]]
    items: list[EntryBlock | Heading] = field(default_factory=list)

    @property
    def blocks(self) -> list[EntryBlock]:
        return [i for i in self.items if isinstance(i, EntryBlock)]


def _is_noise(w: Word, median_h: float) -> bool:
    if not w.text.strip():
        return True
    if w.conf < 30 and not any(c.isalnum() for c in w.text):
        return True
    # Printed column rules come out of OCR as tall thin "words" made of bars.
    return w.height > 3 * median_h and set(w.text) <= set("|!lI1[]")


def _group_lines(words: list[Word]) -> list[Line]:
    if not words:
        return []
    heights = [w.height for w in words if len(w.text) > 1] or [w.height for w in words]
    tol = 0.55 * statistics.median(heights)
    lines: list[list[Word]] = []
    centers: list[float] = []
    for w in sorted(words, key=lambda w: (w.yc, w.x0)):
        if lines and abs(w.yc - centers[-1]) <= tol:
            lines[-1].append(w)
            n = len(lines[-1])
            centers[-1] += (w.yc - centers[-1]) / n
        else:
            lines.append([w])
            centers.append(w.yc)
    return [Line(sorted(ws, key=lambda w: w.x0)) for ws in lines]


def find_columns(words: list[Word], width: int, cfg: LayoutConfig) -> list[tuple[int, int]]:
    """Column extents found from vertical blank strips in the word coverage."""
    if not words:
        return [(0, width)]
    bins = 400
    scale = bins / width
    cover = [0] * bins
    for w in words:
        for b in range(max(0, int(w.x0 * scale)), min(bins, int(w.x1 * scale) + 1)):
            cover[b] += 1
    left = next(i for i, c in enumerate(cover) if c) if any(cover) else 0
    right = bins - next(i for i, c in enumerate(reversed(cover)) if c) if any(cover) else bins
    min_gap = max(2, round(cfg.min_gutter_frac * bins))
    gaps: list[tuple[int, int]] = []
    i = left
    while i < right:
        if cover[i] == 0:
            j = i
            while j < right and cover[j] == 0:
                j += 1
            if j - i >= min_gap:
                gaps.append((i, j))
            i = j
        else:
            i += 1
    edges = [left]
    for g0, g1 in gaps:
        edges.extend([g0, g1])
    edges.append(right)
    cols = [(round(edges[k] / scale), round(edges[k + 1] / scale)) for k in range(0, len(edges), 2)]
    # Merge slivers (e.g. a stray mark in the margin) into their neighbour.
    merged: list[tuple[int, int]] = []
    for c in cols:
        if merged and (
            c[1] - c[0] < cfg.min_column_frac * width
            or merged[-1][1] - merged[-1][0] < cfg.min_column_frac * width
        ):
            merged[-1] = (merged[-1][0], c[1])
        else:
            merged.append(c)
    return merged


def ends_entry(text: str) -> bool:
    """True when a line ends with a registration or renewal number."""
    stripped = text.rstrip(" .,;:)")
    regs = find_regnums(stripped)
    return bool(regs) and regs[-1].end >= len(stripped) - 1


def _segment_column(
    lines: list[Line], col: int, col_box: tuple[int, int], seq: int, cfg: LayoutConfig
) -> list[EntryBlock | Heading]:
    if not lines:
        return []
    col_w = col_box[1] - col_box[0]
    char_ws = [(w.x1 - w.x0) / len(w.text) for ln in lines for w in ln.words if len(w.text) >= 3]
    char_w = statistics.median(char_ws) if char_ws else 10.0
    line_h = statistics.median([ln.y1 - ln.y0 for ln in lines])
    xs = sorted(ln.x0 for ln in lines)
    col_left = xs[max(0, len(xs) // 20)]

    def indented(ln: Line) -> bool:
        return (ln.x0 - col_left) / char_w >= cfg.indent_chars

    def is_heading(ln: Line) -> bool:
        left_gap = ln.x0 - col_box[0]
        right_gap = col_box[1] - ln.x1
        letters = [c for c in ln.text if c.isalpha()]
        upper = bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.8
        centered = left_gap > 0.12 * col_w and right_gap > 0.12 * col_w
        return centered and upper and (ln.x1 - ln.x0) < 0.7 * col_w

    body = [ln for ln in lines if not is_heading(ln)]
    # Indent style: entries end with a full stop, so the lines that start entries are
    # the ones whose previous line ends with "." most often. Compare flush and indented
    # lines on that; fall back to "most lines are indented" when one group is empty.
    pairs = list(itertools.pairwise(body))
    flush_after = [a.text.rstrip().endswith(".") for a, b in pairs if not indented(b)]
    indent_after = [a.text.rstrip().endswith(".") for a, b in pairs if indented(b)]
    if flush_after and indent_after:
        hanging = sum(flush_after) / len(flush_after) >= sum(indent_after) / len(indent_after)
    else:
        hanging = sum(indented(ln) for ln in body) >= len(body) / 2 if body else True

    items: list[EntryBlock | Heading] = []
    current: list[Line] = []
    current_cont = False
    prev: Line | None = None

    def flush() -> None:
        nonlocal current, current_cont
        if current:
            box = (
                min(ln.x0 for ln in current),
                min(ln.y0 for ln in current),
                max(ln.x1 for ln in current),
                max(ln.y1 for ln in current),
            )
            items.append(EntryBlock(current, seq, col, [Box(seq, box)], current_cont))
        current = []
        current_cont = False

    for ln in lines:
        if is_heading(ln):
            flush()
            items.append(Heading(ln.text, col))
            prev = None
            continue
        # Indentation decides. A line ending in a number is not enough on its own: in
        # renewal entries the original registration number often falls at a line end.
        starts = (not indented(ln)) if hanging else indented(ln)
        if prev is not None and ln.y0 - prev.y1 > cfg.gap_factor * line_h:
            starts = True
        if not current:
            current_cont = not starts and not items
            current = [ln]
        elif starts:
            flush()
            current = [ln]
        else:
            current.append(ln)
        prev = ln
    flush()
    return items


_PAGE_NO = re.compile(r"^\[?(\d{1,4})\]?$")


def _page_label(header_words: list[Word]) -> str | None:
    tokens = [w for w in sorted(header_words, key=lambda w: w.x0) if _PAGE_NO.match(w.text)]
    candidates = [t for t in tokens if not (len(t.text) == 4 and t.text.startswith("19"))]
    pool = candidates or tokens
    if not pool:
        return None
    outer = pool[0] if pool[0] is tokens[0] else pool[-1]
    m = _PAGE_NO.match(outer.text)
    return m.group(1) if m else None


def analyze_page(ocr: PageOcr, seq: int, cfg: LayoutConfig | None = None) -> PageLayout:
    cfg = cfg or LayoutConfig()
    heights = [w.height for w in ocr.words if len(w.text) > 1]
    median_h = statistics.median(heights) if heights else 20.0
    words = [w for w in ocr.words if not _is_noise(w, median_h)]
    top = cfg.header_frac * ocr.height
    bottom = (1 - cfg.footer_frac) * ocr.height
    header = [w for w in words if w.yc < top]
    body = [w for w in words if top <= w.yc <= bottom]
    header_text = " ".join(ln.text for ln in _group_lines(header))
    columns = find_columns(body, ocr.width, cfg)
    layout = PageLayout(seq, ocr.width, ocr.height, header_text, _page_label(header), columns)
    for ci, (c0, c1) in enumerate(columns):
        col_words = [w for w in body if c0 <= w.xc <= c1]
        layout.items.extend(_segment_column(_group_lines(col_words), ci, (c0, c1), seq, cfg))
    return layout
