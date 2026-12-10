import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from unrenewed.buildinfo import BuildInfo, build_info
from unrenewed.demo import NOTICE, build_demo, compact_date, long_date, render_pages
from unrenewed.ingest import read_result
from unrenewed.models import PageOcr, Word
from unrenewed.ocr import HocrEngine, OcrError, get_engine, parse_hocr, parse_tesseract_tsv

TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    "1\t1\t0\t0\t0\t0\t0\t0\t1700\t2200\t-1\t\n"
    "5\t1\t1\t1\t1\t1\t120\t200\t80\t24\t96.5\tALONG\n"
    "5\t1\t1\t1\t1\t2\t210\t200\t40\t24\t91.0\tTHE\n"
    "5\t1\t1\t1\t1\t3\t260\t200\t40\t24\t90.0\t \n"
)

HOCR = """<html><body>
<div class='ocr_page' title='image "p.jpg"; bbox 0 0 1700 2200'>
 <span class='ocr_line' title='bbox 120 200 300 224'>
  <span class='ocrx_word' title='bbox 120 200 200 224; x_wconf 96'>ALONG</span>
  <span class='ocrx_word' title='bbox 210 200 250 224; x_wconf 91'><strong>THE</strong></span>
 </span>
</div>
<div class='ocr_page' title='bbox 0 0 10 10'></div>
</body></html>"""


def test_parse_tesseract_tsv() -> None:
    words = parse_tesseract_tsv(TSV)
    assert words == [Word("ALONG", 120, 200, 200, 224, 96.5), Word("THE", 210, 200, 250, 224, 91.0)]


def test_parse_hocr() -> None:
    pages = parse_hocr(HOCR)
    assert len(pages) == 2
    assert (pages[0].width, pages[0].height) == (1700, 2200)
    assert [w.text for w in pages[0].words] == ["ALONG", "THE"]
    assert pages[0].words[1].conf == 91
    assert pages[1].words == []


def test_hocr_engine_reads_sidecar(tmp_path: Path) -> None:
    img = tmp_path / "p.jpg"
    Image.new("RGB", (1700, 2200), "white").save(img)
    with pytest.raises(OcrError):
        HocrEngine().recognize(img)
    img.with_suffix(".hocr").write_text(HOCR)
    page = HocrEngine().recognize(img)
    assert page.engine == "hocr" and len(page.words) == 2


def test_get_engine_rejects_unknown() -> None:
    with pytest.raises(OcrError):
        get_engine("magic")
    assert get_engine("hocr").name == "hocr"


def test_page_ocr_json_round_trip() -> None:
    page = PageOcr(100, 200, [Word("A", 1, 2, 3, 4, 50.0)], "x")
    assert PageOcr.from_json(page.to_json()) == page
    assert page.mean_conf == 50.0
    assert PageOcr(1, 1, [], "x").mean_conf == 0.0


def test_build_info_describe(monkeypatch: pytest.MonkeyPatch) -> None:
    info = BuildInfo("1.2.3", "42", "abcdef1234", None)
    assert info.describe() == "1.2.3 (build 42, abcdef1)"
    assert BuildInfo("1.2.3", None, None, None).describe() == "1.2.3"
    monkeypatch.setenv("UNRENEWED_BUILD_NUMBER", "7")
    build_info.cache_clear()
    try:
        assert build_info().build_number == "7"
        assert build_info().as_dict()["build_number"] == "7"
    finally:
        build_info.cache_clear()


def test_demo_dates() -> None:
    from datetime import date

    assert compact_date(date(1938, 9, 3)) == "3Sept38"
    assert long_date(date(1931, 5, 7)) == "May 7, 1931"


def test_render_pages_flows_into_columns_and_pages(tmp_path: Path) -> None:
    texts = [f"TITLE {i}; w Ann Doe. © Lantern Co.; 1Jan38; EP{1000 + i}." for i in range(200)]
    paths = render_pages(texts, "HEADER", 101, tmp_path)
    assert len(paths) == 2
    with Image.open(paths[0]) as img:
        assert img.size == (1700, 2200)


def test_build_demo_is_deterministic_and_labelled(tmp_path: Path) -> None:
    first = build_demo(tmp_path / "a")
    second = build_demo(tmp_path / "b")
    assert [v.id for v in first] == [v.id for v in second]
    assert all(v.is_demo and v.source == "demo" for v in first)
    t1 = (tmp_path / "a" / "demo" / first[1].id / "truth.jsonl").read_text()
    t2 = (tmp_path / "b" / "demo" / second[1].id / "truth.jsonl").read_text()
    assert t1 == t2
    assert "Catalog of Copyright Entries" in NOTICE
    reg_numbers = [json.loads(line)["reg_number"] for line in t1.splitlines()]
    assert len(reg_numbers) == len(set(reg_numbers))


def _blank_page(tmp_path: Path) -> Path:
    img = Image.new("RGB", (800, 300), "white")
    ImageDraw.Draw(img).text((20, 20), "x", fill="black")
    path = tmp_path / "blank.png"
    img.save(path)
    return path


@pytest.mark.ocr
def test_tesseract_engine(tesseract: None, tmp_path: Path) -> None:
    from unrenewed.ocr import TesseractEngine

    engine = TesseractEngine()
    assert "tesseract" in engine.version().lower()
    page = engine.recognize(_blank_page(tmp_path))
    assert page.width == 800 and page.engine == "tesseract"


@pytest.mark.ocr
def test_demo_pipeline_accuracy(demo_workdir: Path) -> None:
    """End to end on synthetic scans: render → OCR → layout → parse."""
    exact = total = 0
    for volume in build_demo(demo_workdir):
        truth = [
            json.loads(line)
            for line in (demo_workdir / "demo" / volume.id / "truth.jsonl").read_text().splitlines()
        ]
        result = read_result(volume, demo_workdir)
        assert len(result.entries) == len(truth), volume.id
        for want, got in zip(truth, result.entries, strict=True):
            p = got.parsed
            total += 1
            exact += all(
                [
                    p["reg_number"] == want["reg_number"],
                    p["reg_date"] == want["reg_date"],
                    p["renewal_number"] == want["renewal_number"],
                    p["renewal_date"] == want["renewal_date"],
                ]
            )
        for page in result.pages:
            assert page.image_path and page.image_path.startswith("images/")
    assert total > 70
    assert exact / total >= 0.9, f"only {exact}/{total} entries parsed exactly"
