"""Where to find the scan of an entry, as IIIF Image API URLs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PAD = 10  # pixels of context around an entry


@dataclass(frozen=True)
class Scan:
    page_id: int
    seq: int
    label: str | None
    width: int
    height: int
    base: str  # IIIF Image API base URL (local /iiif/<id> or an external service)
    boxes: tuple[tuple[int, int, int, int], ...]  # x, y, w, h
    external: bool

    @property
    def info_url(self) -> str:
        return f"{self.base}/info.json"

    def _region(self) -> str:
        if not self.boxes:
            return "full"
        x0 = max(0, min(b[0] for b in self.boxes) - PAD)
        y0 = max(0, min(b[1] for b in self.boxes) - PAD)
        x1 = min(self.width, max(b[0] + b[2] for b in self.boxes) + PAD)
        y1 = min(self.height, max(b[1] + b[3] for b in self.boxes) + PAD)
        return f"{x0},{y0},{x1 - x0},{y1 - y0}"

    def crop_url(self, max_w: int = 900, max_h: int = 600) -> str:
        return f"{self.base}/{self._region()}/!{max_w},{max_h}/0/default.jpg"

    def page_url(self, max_px: int = 1800) -> str:
        return f"{self.base}/full/!{max_px},{max_px}/0/default.jpg"

    @property
    def page_name(self) -> str:
        return f"page {self.label}" if self.label else f"image {self.seq}"


def _base(page: dict[str, Any]) -> tuple[str, bool]:
    if page.get("image_service"):
        return str(page["image_service"]).rstrip("/"), True
    return f"/iiif/{page['id']}", False


def scans_for(entry: dict[str, Any], pages: dict[int, dict[str, Any]]) -> list[Scan]:
    """One Scan per page an entry appears on, with its boxes on that page."""
    by_seq: dict[int, list[tuple[int, int, int, int]]] = {}
    for b in entry.get("boxes") or []:
        by_seq.setdefault(int(b["seq"]), []).append((b["x"], b["y"], b["w"], b["h"]))
    scans = []
    for seq, boxes in sorted(by_seq.items()):
        page = pages.get(seq)
        if page is None:
            continue
        base, external = _base(page)
        scans.append(
            Scan(
                int(page["id"]),
                seq,
                page.get("label"),
                int(page["width"]),
                int(page["height"]),
                base,
                tuple(boxes),
                external,
            )
        )
    return scans


def first_scan(row: dict[str, Any]) -> Scan | None:
    """Scan of the first page of an entry row that carries its page columns."""
    if row.get("page_id") is None:
        return None
    page = {
        "id": row["page_id"],
        "label": row.get("page_label"),
        "width": row["page_width"],
        "height": row["page_height"],
        "image_service": row.get("image_service"),
    }
    seq = int(row["page_seq"])
    found = scans_for(
        {"boxes": [b for b in row.get("boxes") or [] if int(b["seq"]) == seq]}, {seq: page}
    )
    return found[0] if found else None
