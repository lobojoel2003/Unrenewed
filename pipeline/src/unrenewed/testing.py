"""Helpers for tests that need a PostgreSQL schema or the demo database.

Each helper works in its own schema, selected with ``search_path`` in the
connection URL, so parallel fixtures never see each other's tables.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import psycopg

from unrenewed import db


def schema_url(base: str, schema: str) -> str:
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}options={quote(f'-csearch_path={schema},public')}"


def make_schema(base: str, schema: str) -> str:
    """(Re)create an empty, migrated schema and return a URL that uses it."""
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public")
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        conn.execute(f'CREATE SCHEMA "{schema}"')
    url = schema_url(base, schema)
    with psycopg.connect(url) as conn:
        db.migrate(conn)
    return url


def ingest_demo(workdir: Path) -> None:
    """Render and OCR the synthetic demo volumes into ``workdir`` (needs tesseract)."""
    from unrenewed.demo import build_demo
    from unrenewed.ingest import ingest_volume, write_result
    from unrenewed.ocr import TesseractEngine

    engine = TesseractEngine()
    for volume in build_demo(workdir):
        write_result(ingest_volume(volume, workdir, engine), workdir)


def load_demo(base: str, schema: str, workdir: Path) -> str:
    """A fresh schema holding the already-ingested demo volumes; returns its URL."""
    from unrenewed.db.load import load_result, relink
    from unrenewed.demo import build_demo
    from unrenewed.ingest import read_result

    url = make_schema(base, schema)
    with psycopg.connect(url) as conn:
        for v in build_demo(workdir):  # deterministic: the same volumes as ingested
            load_result(conn, read_result(v, workdir))
        relink(conn)
    return url
