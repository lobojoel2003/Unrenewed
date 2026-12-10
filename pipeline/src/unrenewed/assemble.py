"""Volume-level assembly: sections and entries that run across columns or pages."""

from __future__ import annotations

from collections.abc import Iterable

from unrenewed.catalog import Volume
from unrenewed.layout import Heading, PageLayout, ends_entry
from unrenewed.models import EntryBlock, Section


def _section_from_text(text: str) -> Section | None:
    upper = text.upper()
    if "RENEWAL" in upper:
        return Section.RENEWALS
    if "INDEX" in upper:
        return Section.OTHER
    if "REGISTRATION" in upper or "MUSICAL COMPOSITIONS" in upper:
        return Section.REGISTRATIONS
    return None


def assemble(volume: Volume, pages: Iterable[PageLayout]) -> list[EntryBlock]:
    """Blocks in reading order, each tagged with its section; continuations merged."""
    blocks: list[EntryBlock] = []
    section = volume.default_section
    for page in pages:
        override = volume.section_override(page.seq)
        if override is not None:
            section = override
        elif "RENEWAL" in page.header_text.upper():
            section = Section.RENEWALS
        elif "INDEX" in page.header_text.upper():
            section = Section.OTHER
        for item in page.items:
            if isinstance(item, Heading):
                if override is None:
                    section = _section_from_text(item.text) or section
                continue
            item.section = section
            prev = blocks[-1] if blocks else None
            if (
                item.continuation
                and prev is not None
                and prev.section is section
                and not ends_entry(prev.lines[-1].text)
            ):
                prev.lines.extend(item.lines)
                prev.boxes.extend(item.boxes)
                continue
            blocks.append(item)
    return blocks
