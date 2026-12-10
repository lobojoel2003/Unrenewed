"""IIIF manifests and page images.

Scans are read through the IIIF Presentation API (v2 or v3), which the
Internet Archive and most libraries offer. Each canvas's image service is kept
so the website can show the original scan with a deep-zoom viewer; OCR runs on
a downloaded copy no larger than ``max_px`` on its long side.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from unrenewed import __version__

USER_AGENT = f"Unrenewed/{__version__} (+https://github.com/lobojoel2003/Unrenewed)"
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".jp2", ".webp")


@dataclass(frozen=True)
class Canvas:
    seq: int  # 1-based position in the volume
    label: str | None
    width: int
    height: int
    service: str | None = None  # IIIF Image API base URL
    image_url: str | None = None  # direct image URL or local file path


def _label(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):  # v3 language map: {"none": ["12"]}
        for texts in value.values():
            if texts:
                return str(texts[0])
    if isinstance(value, list) and value:
        return _label(value[0])
    return None


def _service_id(service: Any) -> str | None:
    if isinstance(service, list):
        for s in service:
            found = _service_id(s)
            if found:
                return found
        return None
    if isinstance(service, dict):
        sid = service.get("id") or service.get("@id")
        return str(sid).rstrip("/") if sid else None
    return None


def parse_manifest(data: dict[str, Any]) -> list[Canvas]:
    """Canvases from a IIIF Presentation v2 or v3 manifest."""
    canvases: list[Canvas] = []
    if "items" in data:  # v3
        raw = data["items"]
        for i, c in enumerate(raw, start=1):
            body: dict[str, Any] = {}
            for page in c.get("items", []):
                for anno in page.get("items", []):
                    b = anno.get("body", {})
                    body = b[0] if isinstance(b, list) and b else b
                    break
            canvases.append(
                Canvas(
                    seq=i,
                    label=_label(c.get("label")),
                    width=int(c.get("width") or body.get("width") or 0),
                    height=int(c.get("height") or body.get("height") or 0),
                    service=_service_id(body.get("service")),
                    image_url=body.get("id"),
                )
            )
    else:  # v2
        seqs = data.get("sequences") or [{}]
        for i, c in enumerate(seqs[0].get("canvases", []), start=1):
            images = c.get("images") or [{}]
            res = images[0].get("resource", {})
            canvases.append(
                Canvas(
                    seq=i,
                    label=_label(c.get("label")),
                    width=int(c.get("width") or res.get("width") or 0),
                    height=int(c.get("height") or res.get("height") or 0),
                    service=_service_id(res.get("service")),
                    image_url=res.get("@id"),
                )
            )
    return canvases


def image_request(service: str, region: str = "full", size: str = "max") -> str:
    return f"{service}/{region}/{size}/0/default.jpg"


def http_client(timeout: float = 60.0) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
        follow_redirects=True,
    )


def _get(client: httpx.Client, url: str, attempts: int = 4) -> httpx.Response:
    delay = 2.0
    for attempt in range(1, attempts + 1):
        try:
            resp = client.get(url)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < attempts:
                raise httpx.HTTPStatusError("retryable", request=resp.request, response=resp)
            resp.raise_for_status()
            return resp
        except (httpx.TransportError, httpx.HTTPStatusError):
            if attempt == attempts:
                raise
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")  # pragma: no cover


def fetch_manifest(client: httpx.Client, url: str) -> list[Canvas]:
    return parse_manifest(_get(client, url).json())


def download_canvas(client: httpx.Client, canvas: Canvas, dest: Path, max_px: int = 2600) -> Path:
    """Save a page image for OCR, unless it is already cached at ``dest``."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if canvas.service:
        url = image_request(canvas.service, size=f"!{max_px},{max_px}")
    elif canvas.image_url:
        url = canvas.image_url
    else:
        raise ValueError(f"canvas {canvas.seq} has no image")
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(_get(client, url).content)
    tmp.replace(dest)
    return dest


def local_canvases(image_dir: Path) -> list[Canvas]:
    """Canvases for a folder of page images, in file-name order."""
    files = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
    canvases = []
    for i, path in enumerate(files, start=1):
        with Image.open(path) as img:
            w, h = img.size
        canvases.append(Canvas(i, path.stem, w, h, None, str(path)))
    return canvases
