"""Import settled steerdeck directives and pushback debates into tastelog entries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tastelog.capture import record_correction
from tastelog.models import Correction
from tastelog.store import TasteStore

SETTLED_STATUSES = {
    "settled",
    "auto_settled",
    "pending_delivery",
    "delivered",
    "accepted",
}
IMPORTABLE_OUTCOMES = {
    "auto_settled",
    "escalated",
    "settled",
    "confirmed",
    "pushback",
}


def import_steerdeck(store: TasteStore, path: Path) -> list[Correction]:
    records = load_steerdeck_records(path)
    imported: list[Correction] = []
    seen_keys: set[str] = set()
    for existing in store.list_entries():
        key = str(existing.metadata.get("steerdeck_id") or "")
        if key:
            seen_keys.add(key)
        seen_keys.add(existing.id)
    for record in records:
        identity = str(record.get("id") or record.get("directive_id") or "")
        if identity and identity in seen_keys:
            continue
        entry = _record_from_payload(store, record)
        if entry is None:
            continue
        imported.append(entry)
        seen_keys.add(entry.id)
        if identity:
            seen_keys.add(identity)
    return imported


def load_steerdeck_records(path: Path) -> list[dict[str, Any]]:
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(f"No steerdeck path at {target}")
    if target.is_file():
        return _load_file(target)
    records: list[dict[str, Any]] = []
    for pattern in (
        "**/settled.jsonl",
        "**/*.jsonl",
        "**/debates.json",
        "**/directives.json",
        "**/*.json",
    ):
        for file in sorted(target.glob(pattern)):
            if file.name in {"guards.json"}:
                continue
            records.extend(_load_file(file))
    return _dedupe(records)


def _load_file(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if path.suffix == ".jsonl" or path.name.endswith(".jsonl"):
        records = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                payload.setdefault("_source_file", str(path))
                records.append(payload)
        return records
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    records: list[dict[str, Any]] = []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        if isinstance(payload.get("debates"), list):
            items = payload["debates"]
        elif isinstance(payload.get("directives"), list):
            items = payload["directives"]
        else:
            items = [payload]
    else:
        items = []
    for item in items:
        if isinstance(item, dict):
            item = dict(item)
            item.setdefault("_source_file", str(path))
            records.append(item)
    return records


def _dedupe(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for record in records:
        key = str(record.get("id") or record.get("directive_id") or json.dumps(record, sort_keys=True)[:200])
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    return unique


def _record_from_payload(store: TasteStore, record: dict[str, Any]) -> Correction | None:
    if not _should_import(record):
        return None
    instruction = _instruction(record)
    if not instruction:
        return None
    rationale = _rationale(record)
    files = _files(record)
    snippet = _snippet(record)
    title = _title(instruction, record)
    metadata = {
        "steerdeck_id": str(record.get("id") or record.get("directive_id") or ""),
        "steerdeck_status": str(record.get("status") or record.get("outcome") or ""),
        "steerdeck_session": str(record.get("session_id") or ""),
        "source_file": str(record.get("_source_file") or ""),
        "kind": "debate" if _is_debate(record) else "directive",
    }
    if record.get("sidecar_verdict"):
        metadata["sidecar_verdict"] = record["sidecar_verdict"]
    if record.get("rule_id"):
        metadata["steerdeck_rule_id"] = record["rule_id"]
    return record_correction(
        store,
        title=title,
        message=instruction,
        rationale=rationale,
        source="steerdeck",
        files=files,
        snippet=snippet,
        tags=["steerdeck", "debate" if _is_debate(record) else "settled"],
        metadata={key: value for key, value in metadata.items() if value},
        created_at=str(record.get("settled_at") or record.get("created_at") or "") or None,
    )


def _should_import(record: dict[str, Any]) -> bool:
    status = str(record.get("status") or "").lower()
    outcome = str(record.get("outcome") or "").lower()
    if status in {"withdrawn", "pending_review"}:
        return False
    if outcome in {"withdrawn"}:
        return False
    if _is_debate(record):
        return not outcome or outcome in IMPORTABLE_OUTCOMES
    if status:
        return status in SETTLED_STATUSES or status in {"pushback"}
    return bool(_instruction(record))


def _is_debate(record: dict[str, Any]) -> bool:
    return any(key in record for key in ("supervisor_argument", "sidecar_verdict", "sidecar_argument"))


def _instruction(record: dict[str, Any]) -> str:
    for key in ("instruction", "directive", "text", "message", "title"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _rationale(record: dict[str, Any]) -> str:
    chunks: list[str] = []
    review = record.get("review")
    if isinstance(review, dict):
        argument = str(review.get("argument") or "").strip()
        if argument:
            chunks.append(argument)
        verdict = str(review.get("verdict") or "").strip()
        if verdict:
            chunks.append(f"Sidecar verdict: {verdict}.")
    for key in ("supervisor_argument", "sidecar_argument", "rationale"):
        value = str(record.get(key) or "").strip()
        if value:
            label = key.replace("_", " ")
            chunks.append(f"{label}: {value}" if key != "rationale" else value)
    outcome = str(record.get("outcome") or "").strip()
    if outcome:
        chunks.append(f"Outcome: {outcome}.")
    return "\n".join(chunks)


def _files(record: dict[str, Any]) -> list[str]:
    found: list[str] = []
    review = record.get("review") if isinstance(record.get("review"), dict) else {}
    evidence = []
    if isinstance(review, dict):
        evidence = review.get("evidence") or []
    evidence.extend(record.get("evidence") or [])
    for item in evidence:
        if not isinstance(item, dict):
            continue
        for key in ("ref", "path", "file"):
            value = str(item.get(key) or "").strip()
            if value and value not in found and not value.startswith("http"):
                found.append(value)
    for key in ("files", "file_paths", "paths"):
        values = record.get(key) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            item = str(value).strip()
            if item and item not in found:
                found.append(item)
    return found


def _snippet(record: dict[str, Any]) -> str:
    review = record.get("review") if isinstance(record.get("review"), dict) else {}
    quotes: list[str] = []
    evidence = []
    if isinstance(review, dict):
        evidence = review.get("evidence") or []
    for item in evidence:
        if isinstance(item, dict) and item.get("quote"):
            quotes.append(str(item["quote"]))
    return "\n".join(quotes)


def _title(instruction: str, record: dict[str, Any]) -> str:
    explicit = str(record.get("title") or "").strip()
    if explicit:
        return explicit
    first = instruction.splitlines()[0].strip()
    if len(first) <= 72:
        return first[0].upper() + first[1:] if first else "Steerdeck correction"
    return first[:69].rstrip() + "..."
