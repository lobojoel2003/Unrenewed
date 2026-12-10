"""HTML pages: home, search, record, coverage, Public Domain Day, about, data."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from datetime import date
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse

from unrenewed.db import queries
from unrenewed.export import newly_free_markdown, newly_free_rows
from unrenewed.verdict import LINK_THRESHOLD, RENEWAL_YEARS, SCOPE_YEARS
from unrenewed_web.scans import first_scan, scans_for
from unrenewed_web.state import conn, render, state

router = APIRouter()
Conn = Annotated[psycopg.Connection, Depends(conn)]
PAGE_SIZE = 20


def upcoming_pd_year(today: date) -> int:
    """The Public Domain Day to feature: this year's during January, else next year's."""
    return today.year if today.month == 1 else today.year + 1


def _int(value: str | None, lo: int, hi: int) -> int | None:
    try:
        n = int(value) if value else None
    except ValueError:
        return None
    return n if n is not None and lo <= n <= hi else None


@router.get("/", include_in_schema=False)
def home(request: Request, c: Conn) -> Response:
    today = state(request).settings.today()
    year = upcoming_pd_year(today)
    pd_rows = newly_free_rows(c, year)
    samples = c.execute(
        "SELECT title FROM entry WHERE kind = 'registration' AND title IS NOT NULL"
        " AND NOT needs_review ORDER BY md5(title) LIMIT 4"
    ).fetchall()
    return render(
        request,
        "index.html",
        {
            "stats": queries.stats(c),
            "pd_year": year,
            "pd_count": len(pd_rows),
            "pd_days": (date(year, 1, 1) - today).days,
            "samples": [r[0] for r in samples],
        },
    )


@router.get("/search", include_in_schema=False)
def search(
    request: Request,
    c: Conn,
    q: str = "",
    kind: str = "",
    year_from: Annotated[str | None, Query(alias="from")] = None,
    year_to: Annotated[str | None, Query(alias="to")] = None,
    renewed: str = "",
    page: int = 1,
) -> Response:
    page = max(1, min(page, 500))
    yf, yt = _int(year_from, 1870, 1999), _int(year_to, 1870, 1999)
    renewed_flag = {"yes": True, "no": False}.get(renewed)
    filtered = bool(kind or yf or yt or renewed_flag is not None)
    if q.strip() or filtered:
        result = queries.search(
            c,
            q,
            kind=kind or None,
            year_from=yf,
            year_to=yt,
            renewed=renewed_flag,
            limit=PAGE_SIZE,
            offset=(page - 1) * PAGE_SIZE,
        )
    else:  # a bare /search shows help, not the whole catalog
        result = queries.SearchResult([], 0, "", None)
    today = state(request).settings.today()
    verdicts = queries.quick_verdicts(c, result.rows, today)
    pages = max(1, -(-result.total // PAGE_SIZE))
    return render(
        request,
        "search.html",
        {
            "q": q,
            "kind": kind,
            "year_from": yf,
            "year_to": yt,
            "renewed": renewed,
            "result": result,
            "verdicts": verdicts,
            "page": page,
            "pages": pages,
            "scans": {r["id"]: first_scan(r) for r in result.rows},
            "filtered": filtered,
        },
    )


def record_context(c: psycopg.Connection, entry_id: int, today: date) -> dict[str, Any]:
    view = queries.record(c, entry_id, today)
    if view is None:
        raise HTTPException(404, "There is no record with that number.")
    entry = view.entry
    seqs = sorted({int(b["seq"]) for b in entry["boxes"] or []})
    pages = queries.pages_for(c, entry["volume_id"], seqs)
    pending = c.execute(
        "SELECT count(*) FROM correction WHERE entry_id = %s AND status = 'pending'",
        (entry_id,),
    ).fetchone()
    return {
        "view": view,
        "entry": entry,
        "verdict": view.verdict,
        "scans": scans_for(entry, pages),
        "linked": [(row, first_scan(row)) for row in view.links],
        "found_years": {
            row["renewal_date"].year
            for row in view.links
            if row["renewal_date"] and row["score"] >= LINK_THRESHOLD
        },
        "pending_corrections": pending[0] if pending else 0,
    }


@router.get("/record/{entry_id}", include_in_schema=False)
def record(request: Request, c: Conn, entry_id: int) -> Response:
    ctx = record_context(c, entry_id, state(request).settings.today())
    return render(request, "record.html", ctx)


@router.get("/coverage", include_in_schema=False)
def coverage(request: Request, c: Conn) -> Response:
    vols = queries.volumes(c)
    reg_years: dict[int, int] = {}
    ren_years: dict[int, set[int | None]] = {}
    for v in vols:
        if v["registrations"]:
            reg_years[v["year"]] = reg_years.get(v["year"], 0) + int(v["registrations"])
        if v["renewals"]:
            ren_years.setdefault(v["year"], set()).add(v["half"])
    renewal_status = {
        y: (
            "done"
            if None in ren_years.get(y, set()) or {1, 2} <= ren_years.get(y, set())
            else "partial"
            if y in ren_years
            else "todo"
        )
        for y in RENEWAL_YEARS
    }
    return render(
        request,
        "coverage.html",
        {
            "volumes": vols,
            "registration_years": [(y, reg_years.get(y, 0)) for y in SCOPE_YEARS],
            "renewal_years": list(renewal_status.items()),
            "stats": queries.stats(c),
        },
    )


@router.get("/public-domain-day", include_in_schema=False)
def pd_redirect(request: Request) -> Response:
    year = upcoming_pd_year(state(request).settings.today())
    return RedirectResponse(f"/public-domain-day/{year}", status_code=307)


def _pd_year(year: int) -> int:
    if not 2027 <= year <= 2046:
        raise HTTPException(
            404,
            "Public Domain Day pages cover 2027 to 2046: the years when "
            "renewed songs from 1931 to 1950 become free.",
        )
    return year


@router.get("/public-domain-day/{year:int}", include_in_schema=False)
def public_domain_day(request: Request, c: Conn, year: int) -> Response:
    year = _pd_year(year)
    today = state(request).settings.today()
    rows = newly_free_rows(c, year)
    return render(
        request,
        "pdday.html",
        {
            "year": year,
            "pub_year": year - 96,
            "rows": rows,
            "days": (date(year, 1, 1) - today).days,
            "is_demo": any(r["demo"] for r in rows),
            "years": list(range(2027, 2047)),
        },
    )


@router.get("/public-domain-day/{year:int}.md", include_in_schema=False)
def public_domain_day_md(request: Request, c: Conn, year: int) -> Response:
    rows = newly_free_rows(c, _pd_year(year))
    site = state(request).settings.site_url or str(request.base_url).rstrip("/")
    return Response(newly_free_markdown(rows, year, site), media_type="text/markdown")


@router.get("/about", include_in_schema=False)
def about(request: Request) -> Response:
    return render(request, "about.html", {})


@router.get("/data", include_in_schema=False)
def data(request: Request, c: Conn) -> Response:
    return render(request, "data.html", {"stats": queries.stats(c)})


def _csv_stream(c: psycopg.Connection, kind: str) -> Iterator[str]:
    buf = io.StringIO()
    if kind == "links":
        writer = csv.writer(buf)
        writer.writerow(["registration_id", "renewal_id", "method", "score"])
        for row in queries.iter_links(c):
            writer.writerow(
                [row["registration_id"], row["renewal_id"], row["method"], row["score"]]
            )
        yield buf.getvalue()
        return
    dict_writer = csv.DictWriter(
        buf, fieldnames=list(queries.EXPORT_COLUMNS), extrasaction="ignore"
    )
    dict_writer.writeheader()
    with c.transaction():
        for i, row in enumerate(queries.iter_entries(c), start=1):
            dict_writer.writerow(row)
            if i % 500 == 0:
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate()
    yield buf.getvalue()


@router.get("/data/{name}.csv", include_in_schema=False)
def data_csv(request: Request, name: str) -> Response:
    if name not in ("entries", "links"):
        raise HTTPException(404, "Unknown dataset file.")
    pool = state(request).pool

    def stream() -> Iterator[str]:
        with pool.connection() as c:
            yield from _csv_stream(c, name)

    return StreamingResponse(
        stream(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="unrenewed-{name}.csv"',
        },
    )
