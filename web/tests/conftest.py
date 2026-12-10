"""Web fixtures: a TestClient on the demo database (see the root conftest)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from unrenewed.testing import load_demo
from unrenewed_web.app import create_app
from unrenewed_web.config import Settings

AS_OF = date(2026, 12, 10)
REVIEW_TOKEN = "correct horse battery staple"


def settings_for(url: str, image_root: Path, **kw: object) -> Settings:
    base: dict[str, object] = {
        "database_url": url,
        "image_root": image_root.resolve(),
        "secret_key": "test-secret",
        "review_token": REVIEW_TOKEN,
        "as_of": AS_OF,
    }
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture(scope="session")
def web_db(db_url: str, demo_workdir: Path) -> str:
    """Read-only demo schema for the website tests."""
    return load_demo(db_url, "t_web", demo_workdir)


@pytest.fixture(scope="session")
def client(web_db: str, demo_workdir: Path) -> Iterator[TestClient]:
    with TestClient(create_app(settings_for(web_db, demo_workdir))) as c:
        yield c


@pytest.fixture
def make_client(db_url: str, demo_workdir: Path) -> Iterator[Callable[..., TestClient]]:
    """Factory for a client on a fresh, writable copy of the demo database."""
    opened: list[TestClient] = []

    def factory(schema: str = "t_web_rw", **kw: object) -> TestClient:
        url = load_demo(db_url, schema, demo_workdir)
        c = TestClient(create_app(settings_for(url, demo_workdir, **kw)))
        c.__enter__()
        opened.append(c)
        return c

    yield factory
    for c in opened:
        c.__exit__(None, None, None)


def _csrf_from(html: str) -> str:
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    assert m, "no CSRF token in page"
    return m.group(1)


@pytest.fixture
def csrf_from() -> Callable[[str], str]:
    """Extract the CSRF token from a rendered form."""
    return _csrf_from


@pytest.fixture
def review_token() -> str:
    return REVIEW_TOKEN


@pytest.fixture
def settings_factory() -> Callable[..., Settings]:
    return settings_for
