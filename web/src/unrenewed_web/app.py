"""The Unrenewed website (FastAPI)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from unrenewed import db
from unrenewed.buildinfo import build_info
from unrenewed_web import api, pages, proofread
from unrenewed_web.config import Settings
from unrenewed_web.paths import STATIC
from unrenewed_web.state import AppState, render

log = logging.getLogger("unrenewed_web")


def _csp(settings: Settings) -> str:
    origins = " ".join(settings.iiif_origins)
    return "; ".join(
        [
            "default-src 'self'",
            f"img-src 'self' data: blob: {origins}".strip(),
            f"connect-src 'self' {origins}".strip(),
            "script-src 'self'",
            # OpenSeadragon positions its canvas and overlays with inline styles.
            "style-src 'self' 'unsafe-inline'",
            "font-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    info = build_info()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        st: AppState = app.state.app
        st.pool.open(wait=False)
        if settings.migrate_on_start:
            try:
                with st.pool.connection(timeout=30) as conn:
                    applied = db.migrate(conn)
                if applied:
                    log.info("applied migrations %s", ", ".join(applied))
            except Exception:  # pragma: no cover - surfaced by /healthz
                log.exception("could not migrate the database")
        yield
        st.pool.close()

    app = FastAPI(
        title="Unrenewed",
        version=info.version,
        description="Search 1931–1949 US music copyright registrations and renewals.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.app = AppState(settings)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="unrenewed_session",
        same_site="lax",
        https_only=bool(settings.site_url and settings.site_url.startswith("https")),
        max_age=60 * 60 * 24 * 14,
    )
    csp = _csp(settings)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if not request.url.path.startswith("/api/docs"):
            response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers["X-Unrenewed-Version"] = info.describe()
        return response

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    app.include_router(pages.router)
    app.include_router(proofread.router)
    app.include_router(api.router)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Response:
        if request.url.path.startswith(("/api/", "/iiif/", "/healthz")):
            return JSONResponse(
                {"error": exc.detail}, status_code=exc.status_code, headers=exc.headers
            )
        titles = {404: "Not found", 400: "Bad request", 403: "Not allowed", 429: "Slow down"}
        return render(
            request,
            "error.html",
            {
                "status": exc.status_code,
                "heading": titles.get(exc.status_code, "Something went wrong"),
                "detail": exc.detail if exc.status_code < 500 else None,
            },
            status=exc.status_code,
        )

    return app
