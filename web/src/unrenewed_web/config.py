"""Settings, read once from the environment."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from unrenewed.db import database_url

log = logging.getLogger("unrenewed_web")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    database_url: str
    image_root: Path
    secret_key: str
    review_token: str | None = None
    as_of: date | None = None  # fixed "today" for tests and reproducible screenshots
    site_url: str | None = None
    migrate_on_start: bool = True
    iiif_origins: tuple[str, ...] = ("https://iiif.archive.org",)
    max_image_px: int = 3000
    pool_max: int = 10
    extra: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Settings:
        secret = os.environ.get("UNRENEWED_SECRET_KEY")
        if not secret:
            secret = secrets.token_urlsafe(32)
            log.warning("UNRENEWED_SECRET_KEY is not set: sessions will reset on restart")
        as_of = os.environ.get("UNRENEWED_AS_OF")
        origins = os.environ.get("UNRENEWED_IIIF_ORIGINS", "https://iiif.archive.org")
        return cls(
            database_url=database_url(),
            image_root=Path(os.environ.get("UNRENEWED_IMAGE_ROOT", "work")).resolve(),
            secret_key=secret,
            review_token=os.environ.get("UNRENEWED_REVIEW_TOKEN") or None,
            as_of=date.fromisoformat(as_of) if as_of else None,
            site_url=os.environ.get("UNRENEWED_SITE_URL") or None,
            migrate_on_start=_bool("UNRENEWED_MIGRATE", True),
            iiif_origins=tuple(o.strip().rstrip("/") for o in origins.split() if o.strip()),
            pool_max=int(os.environ.get("UNRENEWED_POOL_MAX", "10")),
        )

    def today(self) -> date:
        return self.as_of or date.today()
