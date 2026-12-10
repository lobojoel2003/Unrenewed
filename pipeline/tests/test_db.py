"""PostgreSQL integration: load, link, search, verdicts, corrections, export."""

import csv
import json
from datetime import date
from pathlib import Path

import psycopg
import pytest

from unrenewed import db
from unrenewed.db import queries
from unrenewed.db.load import load_result, relink
from unrenewed.demo import build_demo
from unrenewed.export import (
    export_dataset,
    newly_free_from_dataset,
    newly_free_markdown,
    newly_free_rows,
)
from unrenewed.ingest import read_result
from unrenewed.verdict import Status

pytestmark = [pytest.mark.db, pytest.mark.ocr]
TODAY = date(2026, 12, 10)


@pytest.fixture
def conn(demo_db: str) -> psycopg.Connection:
    with psycopg.connect(demo_db) as c:
        yield c


def test_migrate_is_idempotent(conn: psycopg.Connection) -> None:
    assert db.migrate(conn) == []
    assert next(v for v, _ in db.migrations()) == "0001"


def test_stats(conn: psycopg.Connection) -> None:
    s = queries.stats(conn)
    assert s["volumes"] == 9
    assert s["registrations"] == 62
    assert s["renewals"] >= 20
    assert s["renewed"] >= 15
    assert s["has_demo"] is True
    assert s["to_review"] > 0


def test_volumes_listing(conn: psycopg.Connection) -> None:
    vols = queries.volumes(conn)
    assert [v["year"] for v in vols] == sorted(v["year"] for v in vols)
    assert all(v["is_demo"] for v in vols)


def test_search_by_words_prefix_and_typo(conn: psycopg.Connection) -> None:
    title = conn.execute(
        "SELECT title FROM entry WHERE kind = 'registration' AND NOT needs_review"
        " ORDER BY id LIMIT 1"
    ).fetchone()[0]
    words = title.split()
    hit = queries.search(conn, " ".join(w.lower() for w in words[:2]))
    assert any(r["title"] == title for r in hit.rows)
    prefix = queries.search(conn, words[-1][:4])
    assert prefix.total >= 1
    typo = queries.search(conn, title.replace("E", "F", 1))
    assert any(r["title"] == title for r in typo.rows)


def test_search_by_number_and_filters(conn: psycopg.Connection) -> None:
    reg_number = conn.execute(
        "SELECT reg_number FROM entry WHERE kind = 'registration' AND reg_number IS NOT NULL"
        " LIMIT 1"
    ).fetchone()[0]
    res = queries.search(conn, reg_number.replace("EP", "E pub. "))
    assert res.exact_number == reg_number
    assert all(r["reg_number"] == reg_number for r in res.rows)
    only_unrenewed = queries.search(conn, "", kind="registration", renewed=False, limit=200)
    assert only_unrenewed.total > 0 and not any(r["renewed"] for r in only_unrenewed.rows)
    renewals = queries.search(conn, "", kind="renewal", limit=200)
    assert all(r["kind"] == "renewal" for r in renewals.rows)
    in_1931 = queries.search(conn, "", year_from=1931, year_to=1931, limit=200)
    assert in_1931.total > 0 and all(r["reg_date"].year == 1931 for r in in_1931.rows)
    assert queries.search(conn, "!!!").total == 0


def _registration(conn: psycopg.Connection, where: str) -> int:
    row = conn.execute(
        f"SELECT e.id FROM entry e WHERE e.kind = 'registration' AND {where} ORDER BY e.id LIMIT 1"
    ).fetchone()
    assert row is not None, where
    return int(row[0])


def test_record_verdicts(conn: psycopg.Connection) -> None:
    renewed = _registration(
        conn,
        "EXISTS (SELECT 1 FROM link l WHERE l.registration_id = e.id"
        " AND l.score >= 0.85) AND extract(year FROM reg_date) = 1938",
    )
    view = queries.record(conn, renewed, TODAY)
    assert view is not None
    assert view.verdict.status is Status.IN_COPYRIGHT
    assert view.links and view.expected_years == [1965, 1966]

    foreign = _registration(conn, "reg_class = 'EF'")
    assert queries.record(conn, foreign, TODAY).verdict.status is Status.LIKELY_RESTORED

    late = _registration(conn, "extract(year FROM reg_date) = 1949")
    assert queries.record(conn, late, TODAY).verdict.status is Status.CHECK

    unrenewed = _registration(
        conn,
        "NOT needs_review AND reg_class = 'EP' AND extract(year FROM reg_date) = 1938"
        " AND NOT EXISTS (SELECT 1 FROM link l WHERE l.registration_id = e.id)",
    )
    v = queries.record(conn, unrenewed, TODAY).verdict
    assert v.status in (Status.LIKELY_PUBLIC_DOMAIN, Status.CHECK)

    renewal = conn.execute("SELECT id FROM entry WHERE kind = 'renewal' LIMIT 1").fetchone()[0]
    assert queries.record(conn, renewal, TODAY).verdict.status in (
        Status.IN_COPYRIGHT,
        Status.PUBLIC_DOMAIN,
    )
    assert queries.record(conn, 10**9, TODAY) is None


def test_near_miss_is_flagged(conn: psycopg.Connection) -> None:
    statuses = [
        queries.record(conn, int(r[0]), TODAY).verdict.headline
        for r in conn.execute(
            "SELECT id FROM entry WHERE kind = 'registration'"
            " AND extract(year FROM reg_date) = 1938"
        ).fetchall()
    ]
    assert "Possible renewal: please compare" in statuses


def test_newly_free_2027(conn: psycopg.Connection) -> None:
    rows = newly_free_rows(conn, 2027)
    assert rows and all(r["published"].startswith("1931") for r in rows)
    md = newly_free_markdown(rows, 2027, "https://example.org")
    assert md.startswith("# Public Domain Day 2027: renewed songs from 1931")
    assert "Demo data" in md and "https://example.org/record/" in md
    assert newly_free_rows(conn, 2040) == []


def test_review_queue(conn: psycopg.Connection) -> None:
    queue = queries.review_queue(conn, limit=5)
    assert queue
    assert queue[0]["parse_conf"] <= queue[-1]["parse_conf"]


def test_export(conn: psycopg.Connection, tmp_path: Path) -> None:
    counts = export_dataset(conn, tmp_path)
    assert (
        counts["entries"] == queries.stats(conn)["registrations"] + queries.stats(conn)["renewals"]
    )
    with (tmp_path / "entries.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == counts["entries"]
    assert set(rows[0]) == set(queries.EXPORT_COLUMNS)
    package = json.loads((tmp_path / "datapackage.json").read_text())
    assert package["licenses"][0]["name"] == "CC0-1.0"
    first = json.loads((tmp_path / "entries.jsonl").read_text().splitlines()[0])
    assert "boxes" in first
    assert first["is_demo"] is True
    # The yearly list can be built from the export alone, and matches the database.
    from_files = newly_free_from_dataset(tmp_path, 2027)
    from_db = newly_free_rows(conn, 2027)
    assert [r["title"] for r in from_files] == [r["title"] for r in from_db]
    assert [r["entry_id"] for r in from_files] == [r["entry_id"] for r in from_db]


def test_corrections_flow_and_reload(empty_db: psycopg.Connection, demo_workdir: Path) -> None:
    conn = empty_db
    volumes = {v.id: v for v in build_demo(demo_workdir)}
    vol = volumes["demo-1939-registrations"]
    load_result(conn, read_result(vol, demo_workdir))
    relink(conn)
    entry = queries.review_queue(conn, limit=1)[0]
    fixed = "FIXED TITLE; w Ann Doe. © Lantern Co.; 24Apr39; EP183452."
    cid = queries.create_correction(conn, entry["id"], fixed, "date was garbled", "tester")
    assert queries.corrections(conn)[0]["id"] == cid
    assert entry["id"] not in [e["id"] for e in queries.review_queue(conn)]
    queries.review_correction(conn, cid, accept=True, reviewer_note="checked against scan")
    after = queries.get_entry(conn, entry["id"])
    assert after["verified"] and after["title"] == "FIXED TITLE"
    assert after["reg_date"] == date(1939, 4, 24)
    with pytest.raises(LookupError):
        queries.review_correction(conn, cid, accept=False)

    other = queries.review_queue(conn, limit=1)
    if other:
        rid = queries.create_correction(conn, other[0]["id"], "x", None, None)
        queries.review_correction(conn, rid, accept=False)
        assert queries.corrections(conn, "rejected")[0]["id"] == rid

    # Re-loading the volume (e.g. after re-OCR) keeps accepted corrections.
    counts = load_result(conn, read_result(vol, demo_workdir))
    assert counts["corrections_reapplied"] == 1
    again = conn.execute(
        "SELECT verified, title FROM entry WHERE entry_key = %s", (entry["entry_key"],)
    ).fetchone()
    assert again == (True, "FIXED TITLE")
    with pytest.raises(LookupError):
        queries.create_correction(conn, 10**9, "x", None, None)
