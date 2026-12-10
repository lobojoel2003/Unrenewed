"""Load ingested volumes into PostgreSQL and keep derived data current."""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from unrenewed.ingest import EntryRecord, IngestResult
from unrenewed.linking import EntryRef, link_entries
from unrenewed.models import EntryKind
from unrenewed.parse import parse_entry
from unrenewed.text import normalize


def _date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def parsed_columns(parsed: dict[str, Any]) -> dict[str, Any]:
    """Database columns derived from a parsed entry (``ParsedEntry.to_json()``)."""
    credits = parsed.get("credits") or []
    claimants = parsed.get("claimants") or []
    authors = "; ".join(c["name"] for c in credits)
    claimant_text = "; ".join(
        f"{c['name']} ({c['relation']})" if c.get("relation") else c["name"] for c in claimants
    )
    reg_number = parsed.get("reg_number")
    return {
        "title": parsed.get("title"),
        "credits": Jsonb(credits),
        "authors": authors or None,
        "claimants": Jsonb(claimants),
        "claimant_text": claimant_text or None,
        "reg_number": reg_number,
        "reg_class": reg_number.rstrip("0123456789") if reg_number else None,
        "reg_date": _date(parsed.get("reg_date")),
        "renewal_number": parsed.get("renewal_number"),
        "renewal_date": _date(parsed.get("renewal_date")),
        "is_arrangement": bool(parsed.get("is_arrangement")),
        "issues": list(parsed.get("issues") or []),
        "title_norm": normalize(parsed.get("title")),
        "authors_norm": normalize(authors),
        "claimant_norm": normalize(" ".join(c["name"] for c in claimants)),
    }


_ENTRY_COLUMNS = (
    "volume_id", "page_id", "ordinal", "entry_key", "kind", "boxes", "ocr_text", "text",
    "ocr_conf", "parse_conf", "needs_review", "title", "credits", "authors", "claimants",
    "claimant_text", "reg_number", "reg_class", "reg_date", "renewal_number", "renewal_date",
    "is_arrangement", "issues", "title_norm", "authors_norm", "claimant_norm",
)  # fmt: skip


def _entry_row(volume_id: str, page_ids: dict[int, int], rec: EntryRecord) -> dict[str, Any]:
    first_seq = rec.boxes[0]["seq"]
    return {
        "volume_id": volume_id,
        "page_id": page_ids[first_seq],
        "ordinal": rec.ordinal,
        "entry_key": rec.entry_key,
        "kind": rec.kind,
        "boxes": Jsonb(rec.boxes),
        "ocr_text": rec.ocr_text,
        "text": rec.ocr_text,
        "ocr_conf": rec.ocr_conf,
        "parse_conf": rec.parse_conf,
        "needs_review": rec.needs_review,
        **parsed_columns(rec.parsed),
    }


def load_result(conn: psycopg.Connection, result: IngestResult) -> dict[str, int]:
    """Replace one volume's pages and entries; re-apply its accepted corrections."""
    v = result.volume
    with conn.transaction():
        conn.execute("DELETE FROM volume WHERE id = %s", (v.id,))
        conn.execute(
            "INSERT INTO volume (id, title, year, half, series, source, archive_id,"
            " manifest_url, is_demo, page_count, ocr_engine)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                v.id,
                v.title,
                v.year,
                v.half,
                v.series,
                v.source,
                v.archive_id,
                v.manifest,
                v.is_demo,
                len(result.pages),
                result.engine,
            ),
        )
        page_ids: dict[int, int] = {}
        for p in result.pages:
            row = conn.execute(
                "INSERT INTO page (volume_id, seq, label, section, width, height,"
                " image_service, image_path, ocr_conf)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    v.id,
                    p.seq,
                    p.label,
                    p.section,
                    p.width,
                    p.height,
                    p.image_service,
                    p.image_path,
                    p.ocr_conf,
                ),
            ).fetchone()
            assert row is not None
            page_ids[p.seq] = int(row[0])
        cols = ", ".join(_ENTRY_COLUMNS)
        placeholders = ", ".join(f"%({c})s" for c in _ENTRY_COLUMNS)
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO entry ({cols}) VALUES ({placeholders})",  # noqa: S608
                [_entry_row(v.id, page_ids, e) for e in result.entries],
            )
        reapplied = _reattach_corrections(conn, v.id)
    return {
        "pages": len(result.pages),
        "entries": len(result.entries),
        "corrections_reapplied": reapplied,
    }


def _reattach_corrections(conn: psycopg.Connection, volume_id: str) -> int:
    rows = conn.execute(
        "SELECT c.id, c.status, c.new_text, e.id FROM correction c"
        " JOIN entry e ON e.volume_id = c.volume_id AND e.entry_key = c.entry_key"
        " WHERE c.volume_id = %s ORDER BY c.reviewed_at NULLS LAST, c.id",
        (volume_id,),
    ).fetchall()
    applied = 0
    for cid, status, new_text, entry_id in rows:
        conn.execute("UPDATE correction SET entry_id = %s WHERE id = %s", (entry_id, cid))
        if status == "accepted":
            apply_text(conn, entry_id, new_text, verified=True)
            applied += 1
    return applied


def apply_text(conn: psycopg.Connection, entry_id: int, text: str, verified: bool) -> None:
    """Replace an entry's text (e.g. an accepted correction) and re-parse it."""
    row = conn.execute("SELECT kind FROM entry WHERE id = %s", (entry_id,)).fetchone()
    if row is None:
        raise LookupError(f"entry {entry_id} not found")
    entry = parse_entry(text, EntryKind(row[0]))
    cols = parsed_columns(entry.to_json())
    assignments = ", ".join(f"{k} = %({k})s" for k in cols)
    conn.execute(
        f"UPDATE entry SET {assignments}, text = %(text)s, parse_conf = %(parse_conf)s,"  # noqa: S608
        " verified = %(verified)s, needs_review = %(needs_review)s, updated_at = now()"
        " WHERE id = %(id)s",
        {
            **cols,
            "text": text,
            "parse_conf": round(entry.completeness, 3),
            "verified": verified,
            "needs_review": not verified,
            "id": entry_id,
        },
    )


def relink(conn: psycopg.Connection) -> dict[str, int]:
    """Recompute every renewal→registration link."""

    def refs(kind: str) -> list[EntryRef]:
        return [
            EntryRef(int(r[0]), r[1], r[2], r[3])
            for r in conn.execute(
                "SELECT id, title, reg_number, reg_date FROM entry WHERE kind = %s", (kind,)
            )
        ]

    links = link_entries(refs("registration"), refs("renewal"))
    with conn.transaction():
        conn.execute("DELETE FROM link")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO link (registration_id, renewal_id, method, score)"
                " VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                [(lk.registration_id, lk.renewal_id, lk.method, lk.score) for lk in links],
            )
    by_method: dict[str, int] = {}
    for lk in links:
        by_method[lk.method] = by_method.get(lk.method, 0) + 1
    return {"links": len(links), **by_method}
