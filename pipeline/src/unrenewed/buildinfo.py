"""Version and build metadata.

The version comes from the installed package metadata. Build number, commit and
build time are written to ``_build.json`` by CI before a wheel or container
image is built, and can be overridden at run time with environment variables
(``UNRENEWED_BUILD_NUMBER``, ``UNRENEWED_GIT_SHA``, ``UNRENEWED_BUILD_DATE``).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from unrenewed import __version__


@dataclass(frozen=True)
class BuildInfo:
    version: str
    build_number: str | None
    commit: str | None
    built_at: str | None

    @property
    def short_commit(self) -> str | None:
        return self.commit[:7] if self.commit else None

    def describe(self) -> str:
        """Human-readable one-liner, e.g. ``0.1.0 (build 42, 1a2b3c4)``."""
        extras = []
        if self.build_number:
            extras.append(f"build {self.build_number}")
        if self.short_commit:
            extras.append(self.short_commit)
        return f"{self.version} ({', '.join(extras)})" if extras else self.version

    def as_dict(self) -> dict[str, str | None]:
        return {
            "version": self.version,
            "build_number": self.build_number,
            "commit": self.commit,
            "built_at": self.built_at,
        }


def _from_file() -> dict[str, str]:
    try:
        raw = resources.files("unrenewed").joinpath("_build.json").read_text("utf-8")
    except (FileNotFoundError, OSError):
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return {k: str(v) for k, v in data.items() if v not in (None, "")}


@lru_cache(maxsize=1)
def build_info() -> BuildInfo:
    stored = _from_file()

    def pick(env: str, key: str) -> str | None:
        return os.environ.get(env) or stored.get(key) or None

    return BuildInfo(
        version=__version__,
        build_number=pick("UNRENEWED_BUILD_NUMBER", "build_number"),
        commit=pick("UNRENEWED_GIT_SHA", "commit"),
        built_at=pick("UNRENEWED_BUILD_DATE", "built_at"),
    )
