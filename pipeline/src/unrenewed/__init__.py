"""Unrenewed: find 1931–1949 US songs whose copyright was never renewed.

The pipeline turns scanned volumes of the US Copyright Office's *Catalog of
Copyright Entries* (music) into structured registration and renewal records,
links renewals back to the original registrations, and explains, for each
work, whether it is likely to be in the public domain.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("unrenewed")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0+unknown"

__all__ = ["__version__"]
