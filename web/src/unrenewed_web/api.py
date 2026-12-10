"""JSON API, IIIF image service and health check."""

from __future__ import annotations

from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from unrenewed.buildinfo import build_info
from unrenewed.db import queries
from unrenewed.text import display_title
from unrenewed.verdict import Verdict
from unrenewed_web import iiif
from unrenewed_web.pages import upcoming_pd_year
from unrenewed_web.scans import first_scan, scans_for
from unrenewed_web.state import conn, state

router = APIRouter()
Conn = Annotated[psycopg.Connection, Depends(conn)]


def _entry_json(row: dict[str, Any], verdict: Verdict | None = None) -> dict[str, Any]:
    out = {
        "id": row["id"],
        "kind": row["kind"],
        "title": display_title(row["title"]),
        "title_as_printed": row["title"],
        "authors": row["authors"],
        "credits": row.get("credits"),
        "claimants": row.get("claimants"),
        "reg_number": row["reg_number"],
        "reg_class": row["reg_class"],
        "reg_date": row["reg_date"].isoformat() if row["reg_date"] else None,
        "renewal_number": row["renewal_number"],
        "renewal_date": row["renewal_date"].isoformat() if row["renewal_date"] else None,
        "text": row["text"],
        "verified": row["verified"],
        "needs_review": row["needs_review"],
        "volume": row["volume_id"],
        "page": row["page_label"] or row["page_seq"],
        "demo": row["is_demo"],
        "url": f"/record/{row['id']}",
    }
    scan = first_scan(row)
    if scan is not None:
        out["scan"] = {"iiif": scan.base, "crop": scan.crop_url()}
    if verdict is not None:
        out["verdict"] = verdict.as_dict()
    return out


@router.get("/api/search", tags=["api"])
def api_search(
    request: Request,
    c: Conn,
    q: str = "",
    kind: Annotated[str | None, Query(pattern="^(registration|renewal)$")] = None,
    year_from: int | None = None,
    year_to: int | None = None,
    renewed: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> dict[str, Any]:
    """Search registrations and renewals; each result carries its verdict."""
    result = queries.search(
        c,
        q,
        kind=kind,
        year_from=year_from,
        year_to=year_to,
        renewed=renewed,
        limit=limit,
        offset=offset,
    )
    verdicts = queries.quick_verdicts(c, result.rows, state(request).settings.today())
    return {
        "query": result.query,
        "total": result.total,
        "exact_number": result.exact_number,
        "results": [_entry_json(r, verdicts[r["id"]]) for r in result.rows],
    }


@router.get("/api/record/{entry_id}", tags=["api"])
def api_record(request: Request, c: Conn, entry_id: int) -> dict[str, Any]:
    """One record with its verdict, renewal search and linked entries."""
    view = queries.record(c, entry_id, state(request).settings.today())
    if view is None:
        raise HTTPException(404, "record not found")
    entry = view.entry
    seqs = sorted({int(b["seq"]) for b in entry["boxes"] or []})
    pages = queries.pages_for(c, entry["volume_id"], seqs)
    data = _entry_json(entry, view.verdict)
    data["scans"] = [
        {"iiif": s.base, "page": s.page_name, "boxes": s.boxes, "crop": s.crop_url()}
        for s in scans_for(entry, pages)
    ]
    data["ocr_text"] = entry["ocr_text"]
    data["renewal_search"] = {
        "expected_years": view.expected_years,
        "coverage": [
            {
                "year": cv.year,
                "processed": cv.processed,
                "volumes": cv.volumes,
                "entries": cv.entries,
            }
            for cv in view.coverage
        ],
        "possible_matches": [
            {
                "title": n.title,
                "renewal_number": n.number,
                "renewal_date": n.date.isoformat() if n.date else None,
                "similarity": n.similarity,
            }
            for n in view.near
        ],
    }
    data["linked"] = [
        {**_entry_json(r), "method": r["method"], "score": r["score"]} for r in view.links
    ]
    return data


@router.get("/api/stats", tags=["api"])
def api_stats(c: Conn) -> dict[str, Any]:
    return dict(queries.stats(c))


@router.get("/api/public-domain-day/{year}", tags=["api"])
def api_pd_day(c: Conn, year: int) -> dict[str, Any]:
    from unrenewed.export import newly_free_rows

    return {"year": year, "published": year - 96, "works": newly_free_rows(c, year)}


@router.get("/api/public-domain-day", tags=["api"])
def api_pd_next(request: Request) -> dict[str, int]:
    return {"year": upcoming_pd_year(state(request).settings.today())}


@router.get("/healthz", tags=["ops"])
def healthz(request: Request) -> Response:
    info = build_info().as_dict()
    try:
        with state(request).pool.connection(timeout=5) as c:
            c.execute("SELECT 1 FROM schema_migrations LIMIT 1")
        return JSONResponse({"status": "ok", "database": "ok", **info})
    except Exception as exc:  # health checks report, never raise
        return JSONResponse(
            {"status": "error", "database": type(exc).__name__, **info}, status_code=503
        )


# ------------------------------------------------------------------ IIIF


def _page(c: psycopg.Connection, page_id: int) -> dict[str, Any]:
    page = queries.get_page(c, page_id)
    if page is None or not page.get("image_path"):
        raise HTTPException(404, "no local image for this page")
    return page


@router.get("/iiif/{page_id}/info.json", tags=["iiif"])
def iiif_info(request: Request, c: Conn, page_id: int) -> Response:
    page = _page(c, page_id)
    base = f"{str(request.base_url).rstrip('/')}/iiif/{page_id}"
    body = iiif.info(base, page["width"], page["height"], state(request).settings.max_image_px)
    return JSONResponse(
        body,
        media_type="application/ld+json",
        headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "public, max-age=3600",
        },
    )


@router.get("/iiif/{page_id}", include_in_schema=False)
def iiif_base(page_id: int) -> Response:
    return Response(status_code=303, headers={"Location": f"/iiif/{page_id}/info.json"})


@router.get("/iiif/{page_id}/{region}/{size}/{rotation}/{quality_fmt}", tags=["iiif"])
def iiif_image(
    request: Request, c: Conn, page_id: int, region: str, size: str, rotation: str, quality_fmt: str
) -> Response:
    page = _page(c, page_id)
    settings = state(request).settings
    try:
        req = iiif.parse_request(
            region,
            size,
            rotation,
            quality_fmt,
            page["width"],
            page["height"],
            settings.max_image_px,
        )
        path = iiif.safe_path(settings.image_root, page["image_path"])
    except iiif.IiifError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not path.exists():
        raise HTTPException(404, "image file is missing on the server")
    data, media_type = iiif.render(path, req)
    return Response(
        data,
        media_type=media_type,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "public, max-age=86400",
        },
    )
