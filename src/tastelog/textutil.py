"""Small text helpers: slugs, markers, tables, path matching."""

from __future__ import annotations

import re
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from tastelog.models import MARKER_END, MARKER_START

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def utcnow() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m-%d")


def slugify(text: str, max_len: int = 48) -> str:
    slug = _SLUG_RE.sub("-", text.lower()).strip("-")
    slug = slug[:max_len].rstrip("-")
    return slug or "correction"


def unique_slug(base: str, existing: set[str]) -> str:
    slug = slugify(base)
    if slug not in existing:
        return slug
    index = 2
    while f"{slug}-{index}" in existing:
        index += 1
    return f"{slug}-{index}"


def html_marker_block(slug: str, body: str) -> str:
    inner = body.strip("\n")
    return f"<!-- {MARKER_START}{slug} -->\n{inner}\n<!-- {MARKER_END}{slug} -->\n"


def hash_marker_block(slug: str, body: str) -> str:
    inner = body.strip("\n")
    return f"# {MARKER_START}{slug}\n{inner}\n# {MARKER_END}{slug}\n"


def upsert_html_block(text: str, slug: str, body: str) -> str:
    block = html_marker_block(slug, body)
    return _upsert_block(text, slug, block, "<!-- ")


def upsert_hash_block(text: str, slug: str, body: str) -> str:
    block = hash_marker_block(slug, body)
    return _upsert_block(text, slug, block, "# ")


def _marker_line_start(text: str, prefix: str, kind: str, slug: str) -> int:
    token = f"{prefix}{kind}{slug}"
    idx = 0
    while True:
        found = text.find(token, idx)
        if found == -1:
            return -1
        end = found + len(token)
        rest = text[end:]
        if not rest or rest[0] in " \t\n" or rest.startswith("-->"):
            return found
        idx = end


def _upsert_block(text: str, slug: str, block: str, prefix: str) -> str:
    start_idx = _marker_line_start(text, prefix, MARKER_START, slug)
    if start_idx >= 0:
        end_idx = _marker_line_start(text[start_idx:], prefix, MARKER_END, slug)
        if end_idx == -1:
            return text[:start_idx] + block
        end_idx += start_idx
        line_end = text.find("\n", end_idx)
        stop = len(text) if line_end == -1 else line_end + 1
        return text[:start_idx] + block + text[stop:]
    if text and not text.endswith("\n"):
        text += "\n"
    if text and not text.endswith("\n\n"):
        text += "\n"
    return text + block


def normalize_path(path: str) -> str:
    cleaned = path.strip().replace("\\", "/")
    if cleaned.startswith("a/") or cleaned.startswith("b/"):
        cleaned = cleaned[2:]
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.lstrip("/")


def path_matches(path: str, patterns: list[str]) -> bool:
    norm = normalize_path(path)
    posix = str(PurePosixPath(norm))
    for pattern in patterns:
        raw = normalize_path(pattern)
        if not raw:
            continue
        if posix == raw or posix.startswith(raw.rstrip("/") + "/"):
            return True
        if fnmatch(posix, raw) or fnmatch(posix, f"**/{raw}"):
            return True
        if raw.endswith("/**") and posix.startswith(raw[:-3]):
            return True
    return False


def path_is_under(path: str, prefixes: list[str]) -> bool:
    norm = normalize_path(path)
    parts = PurePosixPath(norm).parts
    for prefix in prefixes:
        raw = normalize_path(prefix)
        if not raw:
            continue
        prefix_parts = PurePosixPath(raw).parts
        if parts[: len(prefix_parts)] == prefix_parts:
            return True
        if len(prefix_parts) == 1 and prefix_parts[0] in parts:
            return True
    return False


def paths_from_diff(diff: str) -> list[str]:
    found: list[str] = []
    for line in diff.splitlines():
        path = ""
        if line.startswith("+++ b/"):
            path = line[6:]
        elif line.startswith("--- a/"):
            path = line[6:]
        elif line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                path = parts[3][2:] if parts[3].startswith("b/") else parts[3]
        if path and path != "/dev/null":
            norm = normalize_path(path)
            if norm not in found:
                found.append(norm)
    return found


def added_text(diff: str) -> str:
    lines = [line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
    return "\n".join(lines)


def removed_text(diff: str) -> str:
    lines = [line[1:] for line in diff.splitlines() if line.startswith("-") and not line.startswith("---")]
    return "\n".join(lines)


def render_table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    line = "  ".join(header.ljust(widths[index]) for index, header in enumerate(headers))
    rule = "  ".join("-" * widths[index] for index in range(len(headers)))
    body = ["  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)) for row in rows]
    return "\n".join([line, rule, *body])


def dump_yaml(data: object) -> str:
    import yaml

    class LiteralDumper(yaml.SafeDumper):
        pass

    def _str_representer(dumper: yaml.SafeDumper, value: str) -> yaml.Node:
        if "\n" in value:
            return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
        return dumper.represent_scalar("tag:yaml.org,2002:str", value)

    LiteralDumper.add_representer(str, _str_representer)
    return yaml.dump(data, Dumper=LiteralDumper, sort_keys=False, allow_unicode=True)


def load_yaml(text: str) -> object:
    import yaml

    return yaml.safe_load(text) or {}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if content and not content.endswith("\n"):
        content += "\n"
    path.write_text(content, encoding="utf-8")
