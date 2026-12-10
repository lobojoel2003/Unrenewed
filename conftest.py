"""Shared pytest fixtures for the pipeline and web test suites.

Database tests need ``UNRENEWED_TEST_DATABASE_URL``. Each fixture works in its own
PostgreSQL schema (selected through ``search_path`` in the connection URL), so the
read-only demo database and the scratch databases never interfere.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import psycopg
import pytest

from unrenewed.testing import ingest_demo, load_demo, make_schema

TEST_DB_ENV = "UNRENEWED_TEST_DATABASE_URL"


@pytest.fixture(scope="session")
def db_url() -> str:
    url = os.environ.get(TEST_DB_ENV)
    if not url:
        pytest.skip(f"set {TEST_DB_ENV} to run database tests")
    return url


@pytest.fixture
def fresh_db(db_url: str) -> Callable[[str], str]:
    """Factory: ``fresh_db("name")`` → URL of a new empty, migrated schema."""
    return lambda name: make_schema(db_url, f"t_{name}")


@pytest.fixture
def empty_db(fresh_db: Callable[[str], str]) -> Iterator[psycopg.Connection]:
    with psycopg.connect(fresh_db("scratch")) as conn:
        yield conn


@pytest.fixture(scope="session")
def tesseract() -> None:
    if not shutil.which("tesseract"):
        pytest.skip("tesseract is not installed")


@pytest.fixture(scope="session")
def demo_workdir(tmp_path_factory: pytest.TempPathFactory, tesseract: None) -> Path:
    """Render and ingest the synthetic demo volumes once per test session."""
    work = tmp_path_factory.mktemp("work")
    ingest_demo(work)
    return work


@pytest.fixture(scope="session")
def demo_db(db_url: str, demo_workdir: Path) -> str:
    """URL of a schema holding the demo volumes; tests must not modify it."""
    return load_demo(db_url, "t_demo", demo_workdir)
