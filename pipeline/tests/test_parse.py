from datetime import date

import pytest

from unrenewed.models import Claimant, Credit, EntryKind
from unrenewed.parse import parse_claimants, parse_credits, parse_entry, tidy

REG = EntryKind.REGISTRATION
REN = EntryKind.RENEWAL


def test_third_series_registration() -> None:
    e = parse_entry(
        "ALONG THE TRAIL; w Ann Doe, m Ben Roe & Cy Poe. © Lantern Music Co.; 15Nov38; EP89964.",
        REG,
    )
    assert e.title == "ALONG THE TRAIL"
    assert e.credits == [Credit("w", "Ann Doe"), Credit("m", "Ben Roe"), Credit("m", "Cy Poe")]
    assert e.claimants == [Claimant("Lantern Music Co.")]
    assert e.reg_number == "EP89964"
    assert e.reg_class == "EP"
    assert e.reg_date == date(1938, 11, 15)
    assert e.issues == []
    assert e.completeness == 1.0


def test_new_series_registration_spells_dates_out() -> None:
    e = parse_entry(
        "Along the trail; words by Ann Doe, music by Ben Roe. © Nov. 15, 1931; E pub. 41403; "
        "Lantern Music Co., New York.",
        REG,
    )
    assert e.title == "Along the trail"
    assert [c.role for c in e.credits] == ["w", "m"]
    assert e.reg_number == "EP41403"
    assert e.reg_date == date(1931, 11, 15)
    assert e.claimants == [Claimant("Lantern Music Co., New York")]


def test_registration_across_ocr_lines_with_noise() -> None:
    e = parse_entry(
        "HONEYSUCKLE TELE-\nGRAM; w & m Harlan Voss, arr. Edith Pruitt. @ Meridian Song\n"
        "Publishers; SMay39; EU 12345.",
        REG,
    )
    assert e.title == "HONEYSUCKLE TELEGRAM"
    assert e.credits == [Credit("w&m", "Harlan Voss"), Credit("arr", "Edith Pruitt")]
    assert e.is_arrangement
    assert e.reg_number == "EU12345"
    assert e.reg_date == date(1939, 5, 5)
    assert e.claimants[0].name == "Meridian Song Publishers"


def test_third_series_renewal() -> None:
    e = parse_entry(
        "ALONG THE TRAIL; w Ann Doe, m Ben Roe. © 15Nov38; EP89964. Ann Doe (A),\n"
        "Lantern Music Co. (PWH); 3Dec65; R374512.",
        REN,
    )
    assert e.title == "ALONG THE TRAIL"
    assert e.reg_number == "EP89964"
    assert e.reg_date == date(1938, 11, 15)
    assert e.renewal_number == "R374512"
    assert e.renewal_date == date(1965, 12, 3)
    assert e.claimants == [Claimant("Ann Doe", "A"), Claimant("Lantern Music Co.", "PWH")]
    assert e.claimant_text == "Ann Doe (A); Lantern Music Co. (PWH)"
    assert e.issues == []


def test_renewal_older_layout_number_before_claimant() -> None:
    e = parse_entry("LITTLE ROAD; by Jo Ames. © 12Jan38; EF4567. R60140, 25Jan65, Jo Ames (A)", REN)
    assert e.reg_number == "EF4567"
    assert e.renewal_number == "R60140"
    assert e.renewal_date == date(1965, 1, 25)
    assert e.claimants == [Claimant("Jo Ames", "A")]


def test_renewal_citing_long_form_number() -> None:
    e = parse_entry(
        "CALICO COWBOY; w Ann Doe. © 19Feb31; E pub. 41403. Ann Doe (W); 6Jan59; R231044.",
        REN,
    )
    assert e.reg_number == "EP41403"
    assert e.renewal_number == "R231044"
    assert e.claimants == [Claimant("Ann Doe", "W")]


def test_missing_fields_are_reported() -> None:
    e = parse_entry("SOMETHING; w Ann Doe. Lantern Co.; 4May38", REG)
    assert "no © sign found" in e.issues
    assert "no registration number" in e.issues
    assert e.completeness < 1
    r = parse_entry("TITLE; w Ann. © 4May38; EP1234.", REN)
    assert "no renewal number" in r.issues


def test_cross_reference() -> None:
    e = parse_entry("MOON SONG. See LUNA.", REG)
    assert "cross-reference" in e.issues


def test_to_json_round_trip_types() -> None:
    data = parse_entry("A; w B C. © D Co.; 1Jan38; EP1234.", REG).to_json()
    assert data["kind"] == "registration"
    assert data["reg_date"] == "1938-01-01"
    assert data["credits"] == [{"role": "w", "name": "B C"}]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("w Ann Doe, m Ben Roe", [("w", "Ann Doe"), ("m", "Ben Roe")]),
        ("words and music by Ann Doe", [("w&m", "Ann Doe")]),
        ("by Ann Doe and Ben Roe", [("by", "Ann Doe"), ("by", "Ben Roe")]),
        ("m Ben Roe, w Ann Doe", [("m", "Ben Roe"), ("w", "Ann Doe")]),
        ("Ann Doe", [("by", "Ann Doe")]),
        ("lyric by Ann Doe; music by Ben Roe", [("w", "Ann Doe"), ("m", "Ben Roe")]),
        ("tr. Ann Doe", [("tr", "Ann Doe")]),
    ],
)
def test_parse_credits(raw: str, expected: list[tuple[str, str]]) -> None:
    assert [(c.role, c.name) for c in parse_credits(raw)] == expected


def test_parse_claimants() -> None:
    assert parse_claimants("Ann Doe (A) & Ben Roe (C), Lantern Co. (PWH)") == [
        Claimant("Ann Doe", "A"),
        Claimant("Ben Roe", "C"),
        Claimant("Lantern Co.", "PWH"),
    ]
    assert parse_claimants("Lantern Co.") == [Claimant("Lantern Co.")]
    assert parse_claimants("") == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Lantern Music Co.", "Lantern Music Co."),
        ("Ann Doe.", "Ann Doe"),
        (" ; Bros.,", "Bros."),
        ("M.", "M."),
        ("Hollis & Brandt, inc.", "Hollis & Brandt, inc."),
    ],
)
def test_tidy(raw: str, expected: str) -> None:
    assert tidy(raw) == expected
