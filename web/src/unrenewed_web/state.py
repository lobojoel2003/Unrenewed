"""Application state shared by the routes: settings, database pool, templates."""

from __future__ import annotations

import hmac
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from datetime import date
from typing import Any

import psycopg
from fastapi import Request, Response
from fastapi.templating import Jinja2Templates
from psycopg_pool import ConnectionPool

from unrenewed.buildinfo import build_info
from unrenewed.dates import format_date
from unrenewed.parse import RELATION_CODES
from unrenewed.text import display_title
from unrenewed_web.config import Settings
from unrenewed_web.paths import TEMPLATES


def _date_short(d: date | None) -> str:
    return f"{d.day} {d.strftime('%b')} {d.year}" if d else "—"


def _thousands(n: int | None) -> str:
    return f"{n or 0:,}".replace(",", " ")  # thin space, as in print


def make_templates() -> Jinja2Templates:
    templates = Jinja2Templates(directory=str(TEMPLATES))
    env = templates.env
    env.filters.update(
        title=display_title,
        longdate=format_date,
        shortdate=_date_short,
        thousands=_thousands,
    )
    env.globals["build"] = build_info()
    env.globals["relation_names"] = RELATION_CODES
    env.trim_blocks = True
    env.lstrip_blocks = True
    return templates


class AppState:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.pool = ConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=settings.pool_max,
            open=False,
            kwargs={"autocommit": True},
        )
        self.templates = make_templates()
        self.limiter = RateLimiter(limit=20, window=3600)
        self._demo: tuple[float, bool] = (-1e9, False)

    def has_demo(self) -> bool:
        """Whether the database holds synthetic demo volumes (cached for a minute)."""
        checked, value = self._demo
        if time.monotonic() - checked > 60:
            try:
                with self.pool.connection(timeout=5) as c:
                    row = c.execute("SELECT EXISTS (SELECT 1 FROM volume WHERE is_demo)").fetchone()
                value = bool(row and row[0])
            except Exception:  # the page still renders without the banner
                value = False
            self._demo = (time.monotonic(), value)
        return value


def state(request: Request) -> AppState:
    st: AppState = request.app.state.app
    return st


def conn(request: Request) -> Iterator[psycopg.Connection]:
    with state(request).pool.connection() as c:
        yield c


# ------------------------------------------------------------------ CSRF and review


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(24)
        request.session["csrf"] = token
    return str(token)


def csrf_ok(request: Request, submitted: str | None) -> bool:
    expected = request.session.get("csrf")
    return bool(expected and submitted and hmac.compare_digest(str(expected), submitted))


def is_reviewer(request: Request) -> bool:
    return bool(request.session.get("reviewer")) and bool(state(request).settings.review_token)


class RateLimiter:
    """Sliding-window limit per client, in memory (one process)."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit = limit
        self.window = window
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def render(request: Request, name: str, context: dict[str, Any], status: int = 200) -> Response:
    st = state(request)
    base = {
        "request": request,
        "settings": st.settings,
        "today": st.settings.today(),
        "reviewer": is_reviewer(request),
        "csrf": csrf_token(request),
        "nav": name.split(".", maxsplit=1)[0].split("_", maxsplit=1)[0],
        "has_demo": st.has_demo(),
    }
    return st.templates.TemplateResponse(request, name, {**base, **context}, status_code=status)
