from datetime import date

import pytest

from unrenewed.dates import add_years, find_dates, format_date, parse_date
from unrenewed.regnum import RegClass, find_regnums, normalize_regnum, parse_regnum
from unrenewed.text import clean_ocr_text, display_title, normalize, title_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("E pub. 89964", "EP89964"),
        ("E. pub. 89964", "EP89964"),
        ("E unp. 12 345", "EU12345"),
        ("E for. 4567", "EF4567"),
        ("EP89964", "EP89964"),
        ("EP 89964.", "EP89964"),
        ("BP89964", "EP89964"),  # OCR reads E as B
        ("EU12345", "EU12345"),
        ("EF4567", "EF4567"),
        ("R173560", "R173560"),
        ("Rl73560", "R173560"),  # l for 1
        ("EP8996O", "EP89960"),  # O for 0
        ("RE 123456", "RE123456"),
    ],
)
def test_parse_regnum(raw: str, expected: str) -> None:
    assert str(parse_regnum(raw)) == expected


@pytest.mark.parametrize("raw", ["", "EPISODE", "R12", "EP89964Shapiro", "Rondo 12"])
def test_parse_regnum_rejects(raw: str) -> None:
    assert parse_regnum(raw) is None


def test_find_regnums_in_order() -> None:
    text = "© 15Nov40; EP89964. Ann Doe (A); 26Nov67; R424160."
    found = find_regnums(text)
    assert [str(f.value) for f in found] == ["EP89964", "R424160"]
    assert found[0].value.prefix is RegClass.PUBLISHED
    assert found[1].value.is_renewal
    assert text[found[0].start : found[0].end] == "EP89964"


def test_regclass_labels_and_normalize() -> None:
    assert RegClass.FOREIGN.label == "published abroad"
    assert normalize_regnum("E pub. 1") == "EP1"
    assert normalize_regnum(None) is None
    assert normalize_regnum("nothing") is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("15Nov40", date(1940, 11, 15)),
        ("1June38", date(1938, 6, 1)),
        ("3Sept38", date(1938, 9, 3)),
        ("15 Nov. 40", date(1940, 11, 15)),
        ("l5Nov40", date(1940, 11, 15)),
        ("270ct38", date(1938, 10, 27)),  # O read as 0
        ("SMay38", date(1938, 5, 5)),  # 5 read as S
        ("Nov. 15, 1940", date(1940, 11, 15)),
        ("Nov 15 1940", date(1940, 11, 15)),
        ("Sept. 3, 1931", date(1931, 9, 3)),
        ("29Feb40", date(1940, 2, 29)),
    ],
)
def test_parse_date(raw: str, expected: date) -> None:
    assert parse_date(raw) == expected


@pytest.mark.parametrize("raw", ["30Feb40", "32Jan40", "15NOV40", "EP89964", "May 1800"])
def test_parse_date_rejects(raw: str) -> None:
    assert parse_date(raw) is None


def test_find_dates_positions() -> None:
    text = "© 15Nov38; EP1. Ann (A); 3Dec65; R2."
    assert [d.value.year for d in find_dates(text)] == [1938, 1965]


def test_add_years_and_format() -> None:
    assert add_years(date(1940, 2, 29), 1) == date(1941, 3, 1)
    assert add_years(date(1938, 3, 15), 28) == date(1966, 3, 15)
    assert format_date(date(1938, 3, 5)) == "5 March 1938"
    assert format_date(None) == "unknown date"


def test_normalize_and_title_key() -> None:
    assert normalize("  Ain't  It  Café? ") == "aint it cafe"
    assert normalize("Rock & Roll") == "rock and roll"
    assert normalize(None) == ""
    assert title_key("The Lamplighter") == "lamplighter"
    assert title_key("A Ribbon") == "ribbon"


def test_clean_ocr_text_joins_hyphenation() -> None:
    assert clean_ocr_text("MOON-\nLIGHT WALTZ;\nw Ann “Doe”") == 'MOONLIGHT WALTZ; w Ann "Doe"'


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("AIN'T IT A SHAME", "Ain't It a Shame"),
        ("SONG OF THE O'BRIEN GIRL", "Song of the O'Brien Girl"),
        ("FOX-TROT IN THE RAIN", "Fox-Trot in the Rain"),
        ("Along the Santa Fe trail", "Along the Santa Fe trail"),
        ("along the trail", "Along the trail"),
        ("", ""),
        (None, ""),
    ],
)
def test_display_title(raw: str | None, expected: str) -> None:
    assert display_title(raw) == expected
