"""Dataset export (CC0) and the yearly "newly free" list."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg

from unrenewed.buildinfo import build_info
from unrenewed.db import queries
from unrenewed.text import display_title
from unrenewed.verdict import LINK_THRESHOLD


def _plain(value: Any) -> Any:
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


_FIELD_DOCS = {
    "id": ("integer", "Record id (stable within one dataset release)"),
    "kind": ("string", "registration or renewal"),
    "volume_id": ("string", "Catalog volume the entry was read from"),
    "page_seq": ("integer", "Page (image) number within the volume"),
    "title": ("string", "Title as printed"),
    "authors": ("string", "Writers, composers and arrangers, '; '-separated"),
    "claimant_text": ("string", "Copyright claimant(s); renewals add the basis code, e.g. (A)"),
    "reg_number": ("string", "Registration: its number. Renewal: the number it renews"),
    "reg_class": ("string", "EP published in the US, EU unpublished, EF published abroad"),
    "reg_date": ("date", "Registration: publication/registration date. Renewal: original date"),
    "renewal_number": ("string", "Renewal registration number (renewals only)"),
    "renewal_date": ("date", "Renewal registration date (renewals only)"),
    "is_arrangement": ("boolean", "Entry credits an arranger"),
    "verified": ("boolean", "Text checked by a proofreader"),
    "ocr_conf": ("number", "Mean OCR word confidence, 0-100"),
    "parse_conf": ("number", "Share of expected fields found, 0-1"),
    "is_demo": ("boolean", "Synthetic demo record (never true in real releases)"),
    "text": ("string", "Full entry text (proofread where verified)"),
}


def export_dataset(conn: psycopg.Connection, out: Path) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    n_entries = 0
    with (
        (out / "entries.csv").open("w", newline="", encoding="utf-8") as csv_fh,
        (out / "entries.jsonl").open("w", encoding="utf-8") as jsonl_fh,
    ):
        writer = csv.DictWriter(csv_fh, fieldnames=list(queries.EXPORT_COLUMNS))
        writer.writeheader()
        for row in queries.iter_entries(conn):
            plain = {k: _plain(v) for k, v in row.items()}
            writer.writerow({k: plain[k] for k in queries.EXPORT_COLUMNS})
            jsonl_fh.write(json.dumps(plain, ensure_ascii=False) + "\n")
            n_entries += 1
    n_links = 0
    with (out / "links.csv").open("w", newline="", encoding="utf-8") as fh:
        link_writer = csv.writer(fh)
        link_writer.writerow(["registration_id", "renewal_id", "method", "score"])
        for link in queries.iter_links(conn):
            link_writer.writerow(
                [link["registration_id"], link["renewal_id"], link["method"], link["score"]]
            )
            n_links += 1
    info = build_info()
    package = {
        "name": "unrenewed-cce-music",
        "title": "Unrenewed: US music copyright registrations and renewals, 1931-1977",
        "description": "Entries read by OCR from the Catalog of Copyright Entries (music), "
        "with renewals linked to registrations. Machine-read: check the scans.",
        "licenses": [
            {
                "name": "CC0-1.0",
                "path": "https://creativecommons.org/publicdomain/zero/1.0/",
                "title": "CC0 1.0 Universal",
            }
        ],
        "version": info.version,
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "resources": [
            {
                "name": "entries",
                "path": "entries.csv",
                "format": "csv",
                "schema": {
                    "fields": [
                        {"name": k, "type": t, "description": d}
                        for k, (t, d) in _FIELD_DOCS.items()
                    ]
                },
            },
            {
                "name": "entries-full",
                "path": "entries.jsonl",
                "format": "jsonl",
                "description": "Entries with page boxes, parsed credits and claimants",
            },
            {
                "name": "links",
                "path": "links.csv",
                "format": "csv",
                "schema": {
                    "fields": [
                        {"name": "registration_id", "type": "integer"},
                        {"name": "renewal_id", "type": "integer"},
                        {
                            "name": "method",
                            "type": "string",
                            "description": "number, title+date or title",
                        },
                        {"name": "score", "type": "number", "description": "0-1; 0.85+ counts"},
                    ]
                },
            },
        ],
    }
    (out / "datapackage.json").write_text(json.dumps(package, indent=2) + "\n", "utf-8")
    return {"entries": n_entries, "links": n_links}


def newly_free_rows(conn: psycopg.Connection, year: int) -> list[dict[str, Any]]:
    rows = []
    for r in queries.newly_free(conn, year):
        rows.append(
            {
                "title": display_title(r["title"]),
                "authors": r["authors"] or "",
                "published": _plain(r["reg_date"]),
                "registration": r["reg_number"] or "",
                "renewal": r["renewal_number"] or "",
                "renewed_on": _plain(r["renewal_date"]),
                "renewal_claimants": r["claimant_text"] or "",
                "entry_id": r["registration_id"] or r["id"],
                "demo": bool(r["is_demo"]),
            }
        )
    rows.sort(key=lambda x: x["title"].lower())
    return rows


def newly_free_from_dataset(folder: Path, year: int) -> list[dict[str, Any]]:
    """Same rows as :func:`newly_free_rows`, read from an exported dataset folder."""
    pub = str(year - 96)
    best: dict[int, tuple[float, int]] = {}  # renewal id -> (score, registration id)
    with (folder / "links.csv").open(newline="", encoding="utf-8") as fh:
        for link in csv.DictReader(fh):
            score = float(link["score"])
            ren, reg = int(link["renewal_id"]), int(link["registration_id"])
            if score >= LINK_THRESHOLD and score > best.get(ren, (0.0, 0))[0]:
                best[ren] = (score, reg)
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    with (folder / "entries.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            e = json.loads(line)
            if e["kind"] != "renewal" or not str(e.get("reg_date") or "").startswith(pub):
                continue
            key = best.get(int(e["id"]), (0.0, int(e["id"])))[1]
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "title": display_title(e["title"]),
                    "authors": e.get("authors") or "",
                    "published": e["reg_date"],
                    "registration": e.get("reg_number") or "",
                    "renewal": e.get("renewal_number") or "",
                    "renewed_on": e.get("renewal_date"),
                    "renewal_claimants": e.get("claimant_text") or "",
                    "entry_id": key,
                    "demo": bool(e.get("is_demo")),
                }
            )
    rows.sort(key=lambda x: x["title"].lower())
    return rows


def newly_free_markdown(rows: list[dict[str, Any]], year: int, site: str | None = None) -> str:
    pub = year - 96
    lines = [
        f"# Public Domain Day {year}: renewed songs from {pub}",
        "",
        f"On 1 January {year} every US copyright from {pub} expires. These songs were "
        f"renewed in {pub + 27}–{pub + 28}, so they stayed protected for the full 95 years; "
        f"they are free from today. Songs from {pub} that were never renewed have been "
        f"free since {pub + 28}.",
        "",
    ]
    if any(r["demo"] for r in rows):
        lines += ["> **Demo data:** these records are invented for testing.", ""]
    if not rows:
        lines.append("_No renewals for this year have been processed yet._")
    for r in rows:
        link = f"{site.rstrip('/')}/record/{r['entry_id']}" if site else None
        title = f"[{r['title']}]({link})" if link else r["title"]
        by = f", {r['authors']}" if r["authors"] else ""
        lines.append(
            f"- **{title}**{by}. Published {r['published']} ({r['registration']}), "
            f"renewed {r['renewed_on']} ({r['renewal']})."
        )
    return "\n".join(lines) + "\n"
