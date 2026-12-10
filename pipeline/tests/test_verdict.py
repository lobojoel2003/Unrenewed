from datetime import date

import pytest

from unrenewed.verdict import (
    NearMiss,
    RenewalFound,
    Status,
    WorkFacts,
    YearCoverage,
    decide,
    expected_renewal_years,
    renewed_term_end,
)

TODAY = date(2026, 12, 10)


def covered(*years: int) -> list[YearCoverage]:
    return [YearCoverage(y, True, (f"v{y}",), 100) for y in years]


def facts(**kw: object) -> WorkFacts:
    base: dict[str, object] = {
        "title": "ALONG THE TRAIL",
        "term_start": date(1938, 3, 15),
        "reg_class": "EP",
        "coverage": covered(1965, 1966),
    }
    base.update(kw)
    return WorkFacts(**base)  # type: ignore[arg-type]


def codes(v: object) -> set[str]:
    return {w.code for w in v.warnings}  # type: ignore[attr-defined]


def test_expected_years_and_term() -> None:
    assert expected_renewal_years(date(1938, 3, 15)) == [1965, 1966]
    assert renewed_term_end(1931) == date(2027, 1, 1)


def test_unrenewed_us_work_is_likely_public_domain() -> None:
    v = decide(facts(), TODAY)
    assert v.status is Status.LIKELY_PUBLIC_DOMAIN
    assert v.summary == (
        "Published 1938 in the US, registered, no renewal found in the 1965 "
        "and 1966 volumes: likely public domain."
    )
    assert v.free_since == 1966
    assert {"later-arrangements", "sound-recordings"} <= codes(v)
    assert v.status.tone == "free"


def test_renewed_work_is_in_copyright_until_95_years() -> None:
    v = decide(
        facts(renewals=[RenewalFound("R374512", date(1965, 12, 3), 1.0, "Ann Doe (A)")]), TODAY
    )
    assert v.status is Status.IN_COPYRIGHT
    assert v.free_on == date(2034, 1, 1)
    assert "R374512" in v.summary and "Ann Doe (A)" in v.summary
    assert v.headline == "In copyright until the end of 2033"


def test_weak_link_does_not_count_as_renewal() -> None:
    v = decide(facts(renewals=[RenewalFound("R1", None, 0.5)]), TODAY)
    assert v.status is Status.LIKELY_PUBLIC_DOMAIN


def test_renewed_1931_work_is_free_on_public_domain_day_2027() -> None:
    f = facts(
        term_start=date(1931, 6, 1),
        coverage=covered(1958, 1959),
        renewals=[RenewalFound("R1", date(1958, 7, 1))],
    )
    assert decide(f, date(2026, 12, 31)).status is Status.IN_COPYRIGHT
    after = decide(f, date(2027, 1, 1))
    assert after.status is Status.PUBLIC_DOMAIN
    assert after.free_since == 2027


def test_foreign_work_is_probably_restored() -> None:
    v = decide(facts(reg_class="EF"), TODAY)
    assert v.status is Status.LIKELY_RESTORED
    assert "uraa-restoration" in codes(v)
    assert v.free_on == date(2034, 1, 1)
    assert "abroad" in v.summary


def test_renewed_foreign_work_mentions_class() -> None:
    v = decide(facts(reg_class="EF", renewals=[RenewalFound("R1", date(1965, 5, 1))]), TODAY)
    assert v.status is Status.IN_COPYRIGHT
    assert any("EF" in r for r in v.reasons)


def test_unpublished_registration() -> None:
    v = decide(facts(reg_class="EU"), TODAY)
    assert v.status is Status.LIKELY_PUBLIC_DOMAIN
    assert v.summary.startswith("Registered unpublished on 15 March 1938")


def test_missing_volumes_need_checking() -> None:
    v = decide(facts(coverage=[YearCoverage(1965, True), YearCoverage(1966, False)]), TODAY)
    assert v.status is Status.CHECK
    assert "1966 has not been processed" in v.summary
    v = decide(facts(coverage=[]), TODAY)
    assert v.status is Status.CHECK
    assert "1965 and 1966 have not been processed" in v.summary


def test_near_miss_needs_checking() -> None:
    v = decide(facts(near_misses=[NearMiss("ALONG THE TRAIL NO. 2", "R9", None, 0.8)]), TODAY)
    assert v.status is Status.CHECK
    assert "ALONG THE TRAIL NO. 2" in v.summary
    weak = decide(facts(near_misses=[NearMiss("OTHER", "R9", None, 0.5)]), TODAY)
    assert weak.status is Status.LIKELY_PUBLIC_DOMAIN


def test_low_confidence_unverified_entry() -> None:
    v = decide(facts(low_confidence=True), TODAY)
    assert v.status is Status.CHECK
    assert "ocr-confidence" in codes(v)
    assert (
        decide(facts(low_confidence=True, verified=True), TODAY).status
        is Status.LIKELY_PUBLIC_DOMAIN
    )


def test_arrangement_and_film_warnings() -> None:
    v = decide(facts(is_arrangement=True, text="from the film Riverside Rhapsody"), TODAY)
    assert {"arrangement", "film-or-show"} <= codes(v)
    assert "later-arrangements" not in codes(v)
    v = decide(facts(text="in the folio Songs of Home"), TODAY)
    assert "collection" in codes(v)


@pytest.mark.parametrize(
    ("year", "status"),
    [
        (1930, Status.PUBLIC_DOMAIN),
        (1950, Status.OUT_OF_SCOPE),
        (1963, Status.OUT_OF_SCOPE),
        (1964, Status.IN_COPYRIGHT),
        (1977, Status.IN_COPYRIGHT),
    ],
)
def test_years_outside_scope(year: int, status: Status) -> None:
    v = decide(facts(term_start=date(year, 5, 1), coverage=[]), TODAY)
    assert v.status is status


def test_pre_1931_work_before_it_expired_is_out_of_scope() -> None:
    v = decide(facts(term_start=date(1929, 5, 1), coverage=[]), date(2020, 1, 1))
    assert v.status is Status.OUT_OF_SCOPE
    assert "before 1958" in v.summary


def test_unknown_date() -> None:
    v = decide(facts(term_start=None), TODAY)
    assert v.status is Status.CHECK
    assert v.headline == "Date not readable"


def test_as_dict_is_json_ready() -> None:
    d = decide(facts(), TODAY).as_dict()
    assert d["status"] == "likely_public_domain"
    assert d["label"] == "Likely public domain"
    assert isinstance(d["warnings"], list)
    assert all(isinstance(s.label, str) and s.tone for s in Status)
