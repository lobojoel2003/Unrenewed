import json
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from unrenewed.catalog import (
    Volume,
    classify_title,
    dump_catalog,
    load_catalog,
    volumes_from_search,
)
from unrenewed.iiif import image_request, local_canvases, parse_manifest
from unrenewed.linking import EntryRef, link_entries, title_similarity
from unrenewed.models import Section

FIXTURES = Path(__file__).parent / "fixtures"
D = date(1938, 3, 15)


def test_link_by_number() -> None:
    regs = [EntryRef(1, "ALONG THE TRAIL", "EP100", D), EntryRef(2, "OTHER", "EP200", D)]
    rens = [EntryRef(10, "ALONG THE TRAIL", "EP100", D)]
    [link] = link_entries(regs, rens)
    assert (link.registration_id, link.renewal_id, link.method, link.score) == (
        1,
        10,
        "number",
        1.0,
    )


def test_number_match_with_different_title_is_weak() -> None:
    regs = [
        EntryRef(1, "LADYBUG LULLABY", "EP100", date(1938, 1, 1)),
        EntryRef(2, "STARLIGHT SPECIAL", "EP101", D),
    ]
    rens = [EntryRef(10, "STARLIGHT SPECIAL", "EP100", D)]  # misprinted citation
    links = {(lk.registration_id, lk.method): lk.score for lk in link_entries(regs, rens)}
    assert links[(1, "number")] < 0.85
    assert links[(2, "title+date")] == 1.0


def test_link_by_title_and_date_when_number_is_damaged() -> None:
    regs = [EntryRef(1, "DEWDROPS AND DAYDREAMS", "EP158675", D)]
    rens = [EntryRef(10, "DEWDROPS AND DAYDREAMS", "EP158657", D)]
    [link] = link_entries(regs, rens)
    assert link.method == "title+date" and link.score == 1.0


def test_link_by_title_in_same_year_scores_lower() -> None:
    regs = [EntryRef(1, "LEMONADE LANE", "EP1", date(1938, 1, 1))]
    rens = [EntryRef(10, "LEMONADE LANE", None, date(1938, 6, 1))]
    [link] = link_entries(regs, rens)
    assert link.method == "title" and link.score < 0.9


def test_no_link_for_different_titles() -> None:
    regs = [EntryRef(1, "LEMONADE LANE", "EP1", D)]
    assert link_entries(regs, [EntryRef(10, "TUMBLEWEED TANGO", "EP2", D)]) == []
    assert link_entries(regs, [EntryRef(11, "TUMBLEWEED TANGO", None, None)]) == []


def test_title_similarity() -> None:
    assert title_similarity("The Lamplighter", "LAMPLIGHTER") == 1.0
    assert title_similarity("A Kiss at the Fair", "AKISS AT THE FAIR") > 0.85
    assert title_similarity(None, "x") == 0.0


# ------------------------------------------------------------------ catalog


def test_catalog_round_trip(tmp_path: Path) -> None:
    from unrenewed.catalog import SectionRange

    v = Volume(
        id="cce-1965-music-1",
        title='Music "Jan–June"',
        year=1965,
        half=1,
        series="third",
        source="archive.org",
        archive_id="abc123",
        sections=[SectionRange(Section.RENEWALS, 1201, 1340)],
    )
    path = tmp_path / "volumes.toml"
    path.write_text(dump_catalog([v], "# header"), "utf-8")
    [back] = load_catalog(path)
    assert back == v
    assert back.manifest == "https://iiif.archive.org/iiif/3/abc123/manifest.json"
    assert back.section_override(1250) is Section.RENEWALS
    assert back.section_override(10) is None
    assert back.half_label == "January–June"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"id": "Bad Id"}, "volume id"),
        ({"source": "ftp"}, "source"),
        ({"source": "archive.org"}, "archive_id"),
        ({"source": "iiif"}, "manifest_url"),
        ({"source": "local"}, "image_dir"),
    ],
)
def test_volume_validation(kwargs: dict[str, str], message: str) -> None:
    base = {"id": "ok", "title": "t", "year": 1938, "source": "demo"}
    base.update(kwargs)
    with pytest.raises(ValueError, match=message):
        Volume(**base)  # type: ignore[arg-type]


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    entry = '[[volume]]\nid = "a"\ntitle = "t"\nyear = 1938\nsource = "demo"\n'
    (tmp_path / "v.toml").write_text(entry * 2, "utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_catalog(tmp_path / "v.toml")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        (
            "Catalog of Copyright Entries 1965 Music Jan-June 3D Ser Vol 19 Pt 5 Sec 1",
            (1965, 1, "third", ("renewals",)),
        ),
        (
            "Catalog of Copyright Entries 1938 Musical Compositions New Series Vol 33 Pt 3",
            (1938, None, "new", ("registrations",)),
        ),
        (
            "Catalog of Copyright Entries 1947 Music July-Dec 3D Ser Vol 1 Pt 5A",
            (1947, 2, "third", ("registrations",)),
        ),
        ("Catalog of Copyright Entries 1940 Books", None),
        ("Catalog of Copyright Entries 1952 Music Jan-June", None),
    ],
)
def test_classify_title(title: str, expected: tuple[object, ...] | None) -> None:
    got = classify_title(title)
    if expected is None:
        assert got is None
    else:
        assert got is not None
        assert (got.year, got.half, got.series, got.wanted_for) == expected


def test_volumes_from_search_fixture() -> None:
    docs = json.loads((FIXTURES / "archive_search.json").read_text())["response"]["docs"]
    vols = volumes_from_search(docs)
    assert [v.id for v in vols] == [
        "cce-1938-music",
        "cce-1965-music-1",
        "cce-1965-music-2",
        "cce-1965-music-2-2",
    ]
    assert all(v.source == "archive.org" and v.archive_id for v in vols)


# ------------------------------------------------------------------ iiif


def test_parse_manifest_v3() -> None:
    canvases = parse_manifest(json.loads((FIXTURES / "manifest_v3.json").read_text()))
    assert len(canvases) == 2
    c = canvases[0]
    assert (c.seq, c.label, c.width, c.height) == (1, "1", 2550, 3300)
    assert c.service == "https://iiif.example.org/iiif/3/vol%2Fpage1.jp2"
    assert image_request(c.service, size="!100,100").endswith("/full/!100,100/0/default.jpg")


def test_parse_manifest_v2() -> None:
    canvases = parse_manifest(json.loads((FIXTURES / "manifest_v2.json").read_text()))
    assert [c.label for c in canvases] == ["[1]", "2"]
    assert canvases[1].service == "https://iiif.example.org/iiif/2/page2"
    assert canvases[1].width == 1000


def test_local_canvases(tmp_path: Path) -> None:
    for name in ("b.png", "a.jpg"):
        Image.new("RGB", (40, 60)).save(tmp_path / name)
    (tmp_path / "notes.txt").write_text("x")
    canvases = local_canvases(tmp_path)
    assert [c.label for c in canvases] == ["a", "b"]
    assert (canvases[0].width, canvases[0].height) == (40, 60)
