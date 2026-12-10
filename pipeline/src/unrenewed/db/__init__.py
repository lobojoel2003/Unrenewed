"""PostgreSQL access: connections and schema migrations."""

from __future__ import annotations

import os
from importlib import resources

import psycopg

DEFAULT_URL = "postgresql://unrenewed:unrenewed@localhost:5432/unrenewed"


def database_url(explicit: str | None = None) -> str:
    return explicit or os.environ.get("DATABASE_URL") or DEFAULT_URL


def connect(url: str | None = None, autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(database_url(url), autocommit=autocommit)


def migrations() -> list[tuple[str, str]]:
    """``(version, sql)`` pairs in order."""
    folder = resources.files("unrenewed.db").joinpath("migrations")
    files = sorted((f for f in folder.iterdir() if f.name.endswith(".sql")), key=lambda f: f.name)
    return [(f.name.split("_", 1)[0], f.read_text("utf-8")) for f in files]


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply pending migrations; returns the versions applied."""
    applied_now: list[str] = []
    with conn.transaction():
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        # Serialise concurrent migrators (web replicas starting together).
        conn.execute("SELECT pg_advisory_xact_lock(724655)")
        done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        for version, sql in migrations():
            if version in done:
                continue
            conn.execute(sql.encode())
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            applied_now.append(version)
    return applied_now
