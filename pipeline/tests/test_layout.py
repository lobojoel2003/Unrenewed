"""Layout analysis on hand-built word boxes (no OCR needed)."""

from unrenewed.assemble import assemble
from unrenewed.catalog import SectionRange, Volume
from unrenewed.layout import Heading, LayoutConfig, analyze_page, find_columns
from unrenewed.models import PageOcr, Section, Word

W, H = 1700, 2200
LINE = 34
CHAR = 13


def words_for(text: str, x: int, y: int, conf: float = 95.0) -> list[Word]:
    out = []
    for token in text.split():
        w = len(token) * CHAR
        out.append(Word(token, x, y, x + w, y + 24, conf))
        x += w + CHAR
    return out


def column(entries: list[list[str]], x: int, y: int, hanging: bool = True) -> list[Word]:
    words: list[Word] = []
    for lines in entries:
        for i, line in enumerate(lines):
            indent = (30 if i else 0) if hanging else (0 if i else 30)
            words += words_for(line, x + indent, y)
            y += LINE
    return words


def header(text: str, page_no: str) -> list[Word]:
    return [*words_for(text, 120, 80), Word(page_no, 1540, 80, 1580, 104, 96.0)]


ENTRIES = [
    ["ALONG THE TRAIL; w Ann Doe, m Ben", "Roe. © Lantern Co.; 15Nov38;", "EP89964."],
    ["BLUE LANE; w & m Cy Poe. © Hollis", "& Brandt, inc.; 2Jan38; EP10001."],
    ["CEDAR STREET; w Di Moe. © Lantern", "Co.; 3Feb38; EP10002."],
]


def test_two_columns_hanging_indent() -> None:
    words = header("MUSICAL COMPOSITIONS, 1938", "109")
    words += column(ENTRIES[:2], 120, 200)
    words += column(ENTRIES[2:], 900, 200)
    page = analyze_page(PageOcr(W, H, words, "test"), seq=3)
    assert page.label == "109"
    assert "MUSICAL COMPOSITIONS" in page.header_text
    assert len(page.columns) == 2
    blocks = page.blocks
    assert [b.text.split(";")[0] for b in blocks] == [
        "ALONG THE TRAIL",
        "BLUE LANE",
        "CEDAR STREET",
    ]
    assert blocks[0].column == 0 and blocks[2].column == 1
    assert not any(b.continuation for b in blocks)
    assert blocks[0].boxes[0].seq == 3
    assert blocks[0].key.startswith("3:0:")


def test_first_line_indent_style() -> None:
    words = column(ENTRIES, 120, 200, hanging=False)
    page = analyze_page(PageOcr(W, H, words, "test"), seq=1)
    assert len(page.blocks) == 3


def continued(lines: list[str], x: int, y: int) -> list[Word]:
    """Lines that continue an entry from the previous column: all indented."""
    words: list[Word] = []
    for line in lines:
        words += words_for(line, x + 30, y)
        y += LINE
    return words


def test_continuation_across_columns_and_pages_is_merged() -> None:
    first = column([ENTRIES[0], ["DUSK ROAD; w Ed Loe. © Lantern"]], 120, 200)
    first += continued(["Co.; 4Mar38;"], 900, 200)
    first += column(
        [["EAST WIND; w Fay Moe. © Hollis", "Co.; 5Apr38; EP10004. Fay"]], 900, 200 + LINE
    )
    page1 = analyze_page(PageOcr(W, H, first, "test"), seq=1)
    assert [b.continuation for b in page1.blocks] == [False, False, True, False]
    second = continued(["Moe (A).", "More text; R12345."], 120, 200)
    second += column(ENTRIES[1:], 120, 200 + 2 * LINE)
    page2 = analyze_page(PageOcr(W, H, second, "test"), seq=2)
    assert page2.blocks[0].continuation
    vol = Volume(id="t", title="t", year=1938, source="demo", image_dir="x")
    blocks = assemble(vol, [page1, page2])
    titles = [b.text.split(";")[0] for b in blocks]
    assert titles == ["ALONG THE TRAIL", "DUSK ROAD", "EAST WIND", "BLUE LANE", "CEDAR STREET"]
    assert "4Mar38" in blocks[1].text
    assert [b.seq for b in blocks[1].boxes] == [1, 1]
    assert [b.seq for b in blocks[2].boxes] == [1, 2]
    assert blocks[2].text.endswith("R12345.")


def test_headings_switch_sections() -> None:
    words = column(ENTRIES[:1], 120, 200)
    words += words_for("RENEWAL REGISTRATIONS", 330, 330)
    words += column(
        [["GOLD ROAD; w Al Moe. © 1Jan38; EP5. Al Moe (A);", "2Feb65; R5555."]], 120, 400
    )
    page = analyze_page(PageOcr(W, H, words, "test"), seq=1)
    assert any(isinstance(i, Heading) for i in page.items)
    vol = Volume(id="t", title="t", year=1965, source="demo", image_dir="x")
    blocks = assemble(vol, [page])
    assert [b.section for b in blocks] == [Section.REGISTRATIONS, Section.RENEWALS]


def test_running_head_and_overrides() -> None:
    words = header("MUSIC: RENEWALS, 1965", "1241") + column(ENTRIES[:1], 120, 200)
    page = analyze_page(PageOcr(W, H, words, "test"), seq=7)
    assert page.label == "1241"
    vol = Volume(id="t", title="t", year=1965, source="demo", image_dir="x")
    assert assemble(vol, [page])[0].section is Section.RENEWALS
    vol.sections = [SectionRange(Section.OTHER, 7, 7)]
    page = analyze_page(PageOcr(W, H, words, "test"), seq=7)
    assert assemble(vol, [page])[0].section is Section.OTHER


def test_noise_and_rules_are_ignored() -> None:
    words = column(ENTRIES, 120, 200)
    words.append(Word("|", 850, 180, 856, 1900, 20.0))  # printed column rule
    words.append(Word("~", 400, 1500, 410, 1510, 5.0))  # speck
    page = analyze_page(PageOcr(W, H, words, "test"), seq=1)
    assert len(page.columns) == 1
    assert len(page.blocks) == 3


def test_find_columns_merges_slivers() -> None:
    words = [*words_for("x " * 40, 120, 200), Word("·", 1650, 300, 1655, 305, 90.0)]
    cols = find_columns(words, W, LayoutConfig())
    assert len(cols) == 1


def test_empty_page() -> None:
    page = analyze_page(PageOcr(W, H, [], "test"), seq=1)
    assert page.blocks == [] and page.label is None
