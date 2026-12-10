"""Read queries shared by the command line and the website."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row

from unrenewed.db.load import apply_text, relink
from unrenewed.linking import title_similarity
from unrenewed.regnum import find_regnums
from unrenewed.text import normalize
from unrenewed.verdict import (
    LINK_THRESHOLD,
    NearMiss,
    RenewalFound,
    Verdict,
    WorkFacts,
    YearCoverage,
    decide,
    expected_renewal_years,
)

Row = dict[str, Any]

_ENTRY_FIELDS = """
    e.id, e.kind, e.volume_id, e.page_id, e.ordinal, e.entry_key, e.boxes, e.ocr_text, e.text,
    e.title, e.credits, e.authors, e.claimants, e.claimant_text, e.reg_number, e.reg_class,
    e.reg_date, e.renewal_number, e.renewal_date, e.is_arrangement, e.issues, e.ocr_conf,
    e.parse_conf, e.needs_review, e.verified, e.title_norm,
    v.title AS volume_title, v.year AS volume_year, v.half AS volume_half,
    v.is_demo, v.source AS volume_source, v.archive_id,
    p.seq AS page_seq, p.label AS page_label, p.width AS page_width,
    p.height AS page_height, p.image_service, p.image_path
"""
_ENTRY_FROM = "entry e JOIN volume v ON v.id = e.volume_id JOIN page p ON p.id = e.page_id"


def _cur(conn: psycopg.Connection) -> psycopg.Cursor[Row]:
    return conn.cursor(row_factory=dict_row)


# ------------------------------------------------------------------ overview


def stats(conn: psycopg.Connection) -> Row:
    with _cur(conn) as cur:
        row = cur.execute(
            """
            SELECT
              (SELECT count(*) FROM volume) AS volumes,
              (SELECT coalesce(sum(page_count), 0) FROM volume) AS pages,
              (SELECT count(*) FROM entry WHERE kind = 'registration') AS registrations,
              (SELECT count(*) FROM entry WHERE kind = 'renewal') AS renewals,
              (SELECT count(DISTINCT registration_id) FROM link WHERE score >= %s) AS renewed,
              (SELECT count(*) FROM entry WHERE verified) AS verified,
              (SELECT count(*) FROM entry WHERE needs_review AND NOT verified) AS to_review,
              (SELECT count(*) FROM correction WHERE status = 'pending') AS pending,
              (SELECT coalesce(bool_or(is_demo), false) FROM volume) AS has_demo
            """,
            (LINK_THRESHOLD,),
        ).fetchone()
    assert row is not None
    return row


def volumes(conn: psycopg.Connection) -> list[Row]:
    with _cur(conn) as cur:
        return cur.execute(
            """
            SELECT v.*,
              count(e.id) FILTER (WHERE e.kind = 'registration') AS registrations,
              count(e.id) FILTER (WHERE e.kind = 'renewal') AS renewals,
              count(e.id) FILTER (WHERE e.verified) AS verified
            FROM volume v LEFT JOIN entry e ON e.volume_id = v.id
            GROUP BY v.id ORDER BY v.year, v.half NULLS FIRST, v.id
            """
        ).fetchall()


def renewal_coverage(conn: psycopg.Connection, years: list[int]) -> list[YearCoverage]:
    """A year is covered once both half-year volumes (or a whole-year volume) are loaded."""
    with _cur(conn) as cur:
        rows = cur.execute(
            """
            SELECT v.year, v.half, v.id, count(e.id) AS n
            FROM volume v JOIN entry e ON e.volume_id = v.id AND e.kind = 'renewal'
            WHERE v.year = ANY(%s)
            GROUP BY v.year, v.half, v.id
            """,
            (years,),
        ).fetchall()
    out = []
    for y in years:
        mine = [r for r in rows if r["year"] == y]
        halves = {r["half"] for r in mine}
        processed = None in halves or {1, 2} <= halves
        out.append(
            YearCoverage(y, processed, tuple(r["id"] for r in mine), sum(r["n"] for r in mine))
        )
    return out


# ------------------------------------------------------------------ search


@dataclass
class SearchResult:
    rows: list[Row]
    total: int
    query: str
    exact_number: str | None


_REGNUM_ONLY = re.compile(
    r"^\s*(?:E\s*(?:pub|unp|for)\.?\s*|E[PUF]\s*|RE?\s*)\d[\d\s]*\s*$", re.IGNORECASE
)


def _tsquery(qn: str) -> str:
    words = [w for w in qn.split() if w]
    return " & ".join(f"{w}:*" for w in words[:12])


def search(
    conn: psycopg.Connection,
    q: str,
    *,
    kind: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    renewed: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> SearchResult:
    q = (q or "").strip()[:200]
    where: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset, "threshold": LINK_THRESHOLD}
    exact: str | None = None
    order = "e.reg_date NULLS LAST, e.title_norm"
    if q and _REGNUM_ONLY.match(q.upper()):
        found = find_regnums(q.upper())
        exact = str(found[0].value) if found else None
    if exact:
        where.append("(e.reg_number = %(num)s OR e.renewal_number = %(num)s)")
        params["num"] = exact
    elif q:
        qn = normalize(q)
        if not qn:
            return SearchResult([], 0, q, None)
        params["qn"] = qn
        params["tsq"] = _tsquery(qn)
        where.append("(e.search @@ to_tsquery('simple', %(tsq)s) OR e.title_norm %% %(qn)s)")
        order = (
            "ts_rank(e.search, to_tsquery('simple', %(tsq)s))"
            " + similarity(e.title_norm, %(qn)s) DESC, e.reg_date NULLS LAST"
        )
    if kind in ("registration", "renewal"):
        where.append("e.kind = %(kind)s")
        params["kind"] = kind
    if year_from:
        where.append("e.reg_date >= make_date(%(yf)s, 1, 1)")
        params["yf"] = year_from
    if year_to:
        where.append("e.reg_date < make_date(%(yt)s + 1, 1, 1)")
        params["yt"] = year_to
    renewed_expr = (
        "CASE WHEN e.kind = 'renewal' THEN true ELSE EXISTS (SELECT 1 FROM link l"
        " WHERE l.registration_id = e.id AND l.score >= %(threshold)s) END"
    )
    if renewed is not None:
        where.append(f"{renewed_expr} = %(renewed)s")
        params["renewed"] = renewed
    sql = f"""
        SELECT {_ENTRY_FIELDS}, {renewed_expr} AS renewed, count(*) OVER () AS total
        FROM {_ENTRY_FROM}
        {"WHERE " + " AND ".join(where) if where else ""}
        ORDER BY {order}
        LIMIT %(limit)s OFFSET %(offset)s
    """  # noqa: S608 - only fixed fragments are interpolated
    with _cur(conn) as cur:
        rows = cur.execute(sql.encode(), params).fetchall()
    total = int(rows[0]["total"]) if rows else 0
    return SearchResult(rows, total, q, exact)


# ------------------------------------------------------------------ records


def get_entry(conn: psycopg.Connection, entry_id: int) -> Row | None:
    with _cur(conn) as cur:
        return cur.execute(
            f"SELECT {_ENTRY_FIELDS} FROM {_ENTRY_FROM} WHERE e.id = %s",  # noqa: S608
            (entry_id,),
        ).fetchone()


def pages_for(conn: psycopg.Connection, volume_id: str, seqs: list[int]) -> dict[int, Row]:
    with _cur(conn) as cur:
        rows = cur.execute(
            "SELECT * FROM page WHERE volume_id = %s AND seq = ANY(%s)", (volume_id, seqs)
        ).fetchall()
    return {r["seq"]: r for r in rows}


def get_page(conn: psycopg.Connection, page_id: int) -> Row | None:
    with _cur(conn) as cur:
        return cur.execute("SELECT * FROM page WHERE id = %s", (page_id,)).fetchone()


def linked(conn: psycopg.Connection, entry: Row) -> list[Row]:
    """Renewals of a registration, or registrations a renewal renews."""
    mine, other = (
        ("registration_id", "renewal_id")
        if entry["kind"] == "registration"
        else ("renewal_id", "registration_id")
    )
    with _cur(conn) as cur:
        return cur.execute(
            f"SELECT {_ENTRY_FIELDS}, l.method, l.score FROM link l"  # noqa: S608
            f" JOIN entry e ON e.id = l.{other}"
            " JOIN volume v ON v.id = e.volume_id JOIN page p ON p.id = e.page_id"
            f" WHERE l.{mine} = %s ORDER BY l.score DESC, e.renewal_date",
            (entry["id"],),
        ).fetchall()


def near_misses(conn: psycopg.Connection, entry: Row, years: list[int]) -> list[NearMiss]:
    """Renewals in the expected years with a similar title that are not linked."""
    if not entry.get("title_norm"):
        return []
    with _cur(conn) as cur:
        rows = cur.execute(
            """
            SELECT e.id, e.title, e.renewal_number, e.renewal_date, e.reg_date
            FROM entry e JOIN volume v ON v.id = e.volume_id
            WHERE e.kind = 'renewal' AND v.year = ANY(%(years)s)
              AND (similarity(e.title_norm, %(t)s) > 0.3 OR e.reg_date = %(d)s)
              AND NOT EXISTS (SELECT 1 FROM link l WHERE l.renewal_id = e.id
                              AND l.registration_id = %(id)s AND l.score >= %(threshold)s)
            ORDER BY similarity(e.title_norm, %(t)s) DESC LIMIT 20
            """,
            {
                "years": years,
                "t": entry["title_norm"],
                "d": entry["reg_date"],
                "id": entry["id"],
                "threshold": LINK_THRESHOLD,
            },
        ).fetchall()
    misses = []
    for r in rows:
        sim = title_similarity(entry["title"], r["title"])
        if entry["reg_date"] and r["reg_date"] == entry["reg_date"]:
            sim = min(1.0, sim + 0.15)
        if sim >= 0.45:
            misses.append(
                NearMiss(
                    r["title"] or "",
                    r["renewal_number"],
                    r["renewal_date"],
                    round(sim, 3),
                    int(r["id"]),
                )
            )
    misses.sort(key=lambda n: n.similarity, reverse=True)
    return misses[:5]


@dataclass
class RecordView:
    entry: Row
    links: list[Row]
    verdict: Verdict
    coverage: list[YearCoverage]
    near: list[NearMiss]
    expected_years: list[int]


def work_facts(conn: psycopg.Connection, entry: Row) -> tuple[WorkFacts, list[Row], list[int]]:
    links = linked(conn, entry)
    term_start: date | None = entry["reg_date"]
    years = expected_renewal_years(term_start) if term_start else []
    renewals: list[RenewalFound]
    if entry["kind"] == "renewal":
        renewals = [
            RenewalFound(
                entry["renewal_number"] or "renewal",
                entry["renewal_date"],
                1.0,
                entry["claimant_text"] or "",
            )
        ]
        reg_class = entry["reg_class"]
    else:
        renewals = [
            RenewalFound(
                r["renewal_number"] or "renewal",
                r["renewal_date"],
                float(r["score"]),
                r["claimant_text"] or "",
            )
            for r in links
        ]
        reg_class = entry["reg_class"]
    facts = WorkFacts(
        title=entry["title"] or "",
        term_start=term_start,
        reg_class=reg_class,
        renewals=renewals,
        coverage=renewal_coverage(conn, years) if years else [],
        near_misses=(
            near_misses(conn, entry, years) if years and entry["kind"] == "registration" else []
        ),
        is_arrangement=bool(entry["is_arrangement"]),
        low_confidence=bool(entry["needs_review"]),
        verified=bool(entry["verified"]),
        text=entry["text"] or "",
    )
    return facts, links, years


def record(conn: psycopg.Connection, entry_id: int, as_of: date) -> RecordView | None:
    entry = get_entry(conn, entry_id)
    if entry is None:
        return None
    facts, links, years = work_facts(conn, entry)
    return RecordView(entry, links, decide(facts, as_of), facts.coverage, facts.near_misses, years)


def quick_verdicts(conn: psycopg.Connection, rows: list[Row], as_of: date) -> dict[int, Verdict]:
    """Verdicts for a page of search results."""
    return {int(r["id"]): decide(work_facts(conn, r)[0], as_of) for r in rows}


# ------------------------------------------------------------------ public domain day


def newly_free(conn: psycopg.Connection, year: int) -> list[Row]:
    """Renewed works whose 95-year term ends on 31 December of ``year - 1``."""
    pub_year = year - 96
    with _cur(conn) as cur:
        return cur.execute(
            f"""
            SELECT DISTINCT ON (coalesce(l.registration_id, e.id))
              {_ENTRY_FIELDS}, l.registration_id
            FROM {_ENTRY_FROM}
            LEFT JOIN link l ON l.renewal_id = e.id AND l.score >= %s
            WHERE e.kind = 'renewal'
              AND e.reg_date >= make_date(%s, 1, 1) AND e.reg_date < make_date(%s, 1, 1)
            ORDER BY coalesce(l.registration_id, e.id), l.score DESC NULLS LAST
            """,  # noqa: S608
            (LINK_THRESHOLD, pub_year, pub_year + 1),
        ).fetchall()


# ------------------------------------------------------------------ proofreading


def review_queue(conn: psycopg.Connection, limit: int = 30, offset: int = 0) -> list[Row]:
    with _cur(conn) as cur:
        return cur.execute(
            f"""
            SELECT {_ENTRY_FIELDS}, count(*) OVER () AS total
            FROM {_ENTRY_FROM}
            WHERE e.needs_review AND NOT e.verified
              AND NOT EXISTS (SELECT 1 FROM correction c
                              WHERE c.entry_id = e.id AND c.status = 'pending')
            ORDER BY e.parse_conf, e.ocr_conf, e.id
            LIMIT %s OFFSET %s
            """,  # noqa: S608
            (limit, offset),
        ).fetchall()


def create_correction(
    conn: psycopg.Connection, entry_id: int, new_text: str, note: str | None, submitter: str | None
) -> int:
    with conn.transaction():
        entry = conn.execute(
            "SELECT volume_id, entry_key, text FROM entry WHERE id = %s", (entry_id,)
        ).fetchone()
        if entry is None:
            raise LookupError(f"entry {entry_id} not found")
        row = conn.execute(
            "INSERT INTO correction (entry_id, volume_id, entry_key, old_text, new_text, note,"
            " submitter) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (entry_id, entry[0], entry[1], entry[2], new_text, note or None, submitter or None),
        ).fetchone()
    assert row is not None
    return int(row[0])


def corrections(conn: psycopg.Connection, status: str = "pending", limit: int = 50) -> list[Row]:
    with _cur(conn) as cur:
        return cur.execute(
            "SELECT c.*, e.kind, e.title FROM correction c LEFT JOIN entry e ON e.id = c.entry_id"
            " WHERE c.status = %s ORDER BY c.created_at LIMIT %s",
            (status, limit),
        ).fetchall()


def review_correction(
    conn: psycopg.Connection, correction_id: int, accept: bool, reviewer_note: str | None = None
) -> Row:
    """Accept (apply and mark verified) or reject a pending correction."""
    with conn.transaction(), _cur(conn) as cur:
        c = cur.execute(
            "SELECT * FROM correction WHERE id = %s FOR UPDATE", (correction_id,)
        ).fetchone()
        if c is None or c["status"] != "pending":
            raise LookupError(f"no pending correction {correction_id}")
        if accept:
            if c["entry_id"] is None:
                raise LookupError("the entry for this correction no longer exists")
            apply_text(conn, int(c["entry_id"]), c["new_text"], verified=True)
        cur.execute(
            "UPDATE correction SET status = %s, reviewed_at = now(), reviewer_note = %s"
            " WHERE id = %s",
            ("accepted" if accept else "rejected", reviewer_note or None, correction_id),
        )
    if accept:
        relink(conn)
    return c


# ------------------------------------------------------------------ export


EXPORT_COLUMNS = (
    "id", "kind", "volume_id", "page_seq", "title", "authors", "claimant_text",
    "reg_number", "reg_class", "reg_date", "renewal_number", "renewal_date",
    "is_arrangement", "verified", "ocr_conf", "parse_conf", "is_demo", "text",
)  # fmt: skip


def iter_entries(conn: psycopg.Connection, batch: int = 2000) -> Iterator[Row]:
    with conn.cursor(name="export_entries", row_factory=dict_row) as cur:
        cur.itersize = batch
        cur.execute(
            "SELECT e.id, e.kind, e.volume_id, p.seq AS page_seq, e.title, e.authors,"
            " e.claimant_text, e.reg_number, e.reg_class, e.reg_date, e.renewal_number,"
            " e.renewal_date, e.is_arrangement, e.verified, e.ocr_conf, e.parse_conf, e.text,"
            " v.is_demo, e.boxes, e.credits, e.claimants"
            " FROM entry e JOIN page p ON p.id = e.page_id JOIN volume v ON v.id = e.volume_id"
            " ORDER BY e.volume_id, e.ordinal"
        )
        yield from cur


def iter_links(conn: psycopg.Connection) -> Iterator[Row]:
    with _cur(conn) as cur:
        yield from cur.execute(
            "SELECT registration_id, renewal_id, method, score FROM link"
            " ORDER BY registration_id, renewal_id"
        )
