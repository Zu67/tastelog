"""Record a structured correction into `.tastelog/entries/`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tastelog.models import SOURCES, Correction
from tastelog.store import TasteStore
from tastelog.textutil import slugify, today, unique_slug, utcnow


def record_correction(
    store: TasteStore,
    *,
    title: str,
    message: str,
    rationale: str = "",
    source: str = "manual",
    files: list[str] | None = None,
    diff: str = "",
    snippet: str = "",
    bad_diff: str = "",
    good_diff: str = "",
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    entry_id: str | None = None,
    created_at: str | None = None,
) -> Correction:
    title = title.strip()
    message = message.strip()
    if not title:
        raise ValueError("A correction title is required.")
    if not message:
        raise ValueError("A correction message is required.")
    if source not in SOURCES:
        raise ValueError(f"Unknown source {source!r}. Use one of: {', '.join(SOURCES)}")
    existing = store.existing_ids()
    if entry_id:
        slug = entry_id
    else:
        slug = unique_slug(f"{today()}-{slugify(title)}", existing)
    entry = Correction(
        id=slug,
        title=title,
        message=message,
        rationale=rationale.strip(),
        source=source,  # type: ignore[arg-type]
        created_at=created_at or utcnow(),
        files=_unique(files or []),
        diff=diff.strip("\n"),
        snippet=snippet.strip("\n"),
        bad_diff=bad_diff.strip("\n"),
        good_diff=good_diff.strip("\n"),
        tags=_unique(tags or []),
        metadata=metadata or {},
    )
    store.save_entry(entry)
    return entry


def read_optional_file(path: str | Path | None) -> str:
    if not path:
        return ""
    target = Path(path)
    if str(path) == "-":
        import sys

        return sys.stdin.read()
    return target.read_text(encoding="utf-8")


def _unique(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        item = value.strip()
        if item and item not in seen:
            seen.append(item)
    return seen
