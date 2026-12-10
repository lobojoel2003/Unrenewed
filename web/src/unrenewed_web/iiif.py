"""A small IIIF Image API 3.0 (level 1) server for page images stored locally.

Volumes from the Internet Archive are viewed through its own IIIF service. Scans
that only exist on this server (local collections, the synthetic demo) are
served here so the same viewer and crop URLs work for both.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image

FORMATS = {
    "jpg": ("JPEG", "image/jpeg"),
    "png": ("PNG", "image/png"),
    "webp": ("WEBP", "image/webp"),
}


class IiifError(ValueError):
    """A request the server cannot satisfy (maps to HTTP 400)."""


@dataclass(frozen=True)
class Request:
    region: tuple[int, int, int, int]  # x, y, w, h in source pixels
    size: tuple[int, int]
    gray: bool
    fmt: str


def info(base_url: str, width: int, height: int, max_px: int) -> dict[str, object]:
    factors = [f for f in (1, 2, 4, 8, 16) if max(width, height) / f >= 256]
    return {
        "@context": "http://iiif.io/api/image/3/context.json",
        "id": base_url,
        "type": "ImageService3",
        "protocol": "http://iiif.io/api/image",
        "profile": "level1",
        "width": width,
        "height": height,
        "maxWidth": max_px,
        "maxHeight": max_px,
        "tiles": [{"width": 512, "scaleFactors": factors or [1]}],
        "extraFormats": ["png", "webp"],
        "extraQualities": ["gray"],
    }


_INT = r"\d+(?:\.\d+)?"


def _region(spec: str, w: int, h: int) -> tuple[int, int, int, int]:
    if spec == "full":
        return 0, 0, w, h
    if spec == "square":
        s = min(w, h)
        return (w - s) // 2, (h - s) // 2, s, s
    pct = spec.startswith("pct:")
    m = re.fullmatch(rf"({_INT}),({_INT}),({_INT}),({_INT})", spec[4:] if pct else spec)
    if not m:
        raise IiifError(f"bad region {spec!r}")
    x, y, rw, rh = (float(g) for g in m.groups())
    if pct:
        x, y, rw, rh = x * w / 100, y * h / 100, rw * w / 100, rh * h / 100
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(w, int(x + rw)), min(h, int(y + rh))
    if x1 <= x0 or y1 <= y0:
        raise IiifError("region is outside the image")
    return x0, y0, x1 - x0, y1 - y0


def _size(spec: str, rw: int, rh: int, max_px: int) -> tuple[int, int]:
    upscale = spec.startswith("^")
    spec = spec.lstrip("^")
    if spec in ("max", "full"):
        tw, th = rw, rh
        scale = min(1.0, max_px / max(tw, th))
        return max(1, round(tw * scale)), max(1, round(th * scale))
    if spec.startswith("pct:"):
        f = float(spec[4:]) / 100
        tw, th = round(rw * f), round(rh * f)
    else:
        m = re.fullmatch(r"(!)?(\d*),(\d*)", spec)
        if not m or (not m.group(2) and not m.group(3)):
            raise IiifError(f"bad size {spec!r}")
        bang, sw, sh = m.group(1), m.group(2), m.group(3)
        if bang:
            if not (sw and sh):
                raise IiifError("!w,h needs both width and height")
            f = min(int(sw) / rw, int(sh) / rh)
            tw, th = round(rw * f), round(rh * f)
        elif sw and sh:
            tw, th = int(sw), int(sh)
        elif sw:
            tw = int(sw)
            th = round(rh * tw / rw)
        else:
            th = int(sh)
            tw = round(rw * th / rh)
    if not upscale and (tw > rw or th > rh):
        f = min(rw / tw, rh / th)
        tw, th = round(tw * f), round(th * f)
    if tw < 1 or th < 1 or tw > max_px or th > max_px:
        raise IiifError("requested size is out of range")
    return tw, th


def parse_request(
    region: str, size: str, rotation: str, quality_fmt: str, width: int, height: int, max_px: int
) -> Request:
    if rotation not in ("0", "0.0"):
        raise IiifError("only rotation 0 is supported")
    quality, _, fmt = quality_fmt.rpartition(".")
    if quality not in ("default", "color", "gray") or fmt not in FORMATS:
        raise IiifError(f"unsupported quality or format {quality_fmt!r}")
    rect = _region(region, width, height)
    return Request(rect, _size(size, rect[2], rect[3], max_px), quality == "gray", fmt)


@lru_cache(maxsize=8)
def _open(path: str, mtime: float) -> Image.Image:
    img = Image.open(path)
    img.load()
    return img.convert("RGB") if img.mode not in ("RGB", "L") else img


@lru_cache(maxsize=256)
def _render(path: str, mtime: float, req: Request) -> bytes:
    img = _open(path, mtime)
    x, y, w, h = req.region
    out = img.crop((x, y, x + w, y + h))
    if out.size != req.size:
        out = out.resize(req.size, Image.Resampling.LANCZOS)
    if req.gray:
        out = out.convert("L")
    buf = io.BytesIO()
    pil_fmt = FORMATS[req.fmt][0]
    out.save(buf, pil_fmt, **({"quality": 85, "optimize": True} if pil_fmt == "JPEG" else {}))
    return buf.getvalue()


def render(path: Path, req: Request) -> tuple[bytes, str]:
    data = _render(str(path), path.stat().st_mtime, req)
    return data, FORMATS[req.fmt][1]


def safe_path(root: Path, relative: str) -> Path:
    """Resolve ``relative`` under ``root``, refusing anything that escapes it."""
    candidate = (root / relative).resolve()
    if root != candidate and root not in candidate.parents:
        raise IiifError("image path escapes the image root")
    return candidate
