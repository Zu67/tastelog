from __future__ import annotations

from pathlib import Path

from tastelog.import_steerdeck import import_steerdeck
from tastelog.store import TasteStore

FIXTURES = Path(__file__).parent / "fixtures" / "steerdeck"


def test_import_jsonl_settled_directives(store: TasteStore) -> None:
    imported = import_steerdeck(store, FIXTURES / "settled.jsonl")
    ids = {item.metadata.get("steerdeck_id") for item in imported}
    assert ids == {"dir-fallback01", "dir-auth02"}
    fallback = next(item for item in imported if item.metadata["steerdeck_id"] == "dir-fallback01")
    assert fallback.source == "steerdeck"
    assert "fail the load" in fallback.message
    assert "src/ingest.py" in fallback.files
    assert "silent empty DataFrame" in fallback.rationale
    assert "return pd.DataFrame()" in fallback.snippet


def test_import_skips_withdrawn(store: TasteStore) -> None:
    imported = import_steerdeck(store, FIXTURES / "settled.jsonl")
    messages = [item.message for item in imported]
    assert all("rewrite the whole repo" not in message for message in messages)


def test_import_pushback_debates(store: TasteStore) -> None:
    imported = import_steerdeck(store, FIXTURES / "debates.json")
    assert len(imported) == 1
    debate = imported[0]
    assert "DuckDB" in debate.message
    assert debate.metadata["kind"] == "debate"
    assert debate.metadata["sidecar_verdict"] == "pushback"
    assert "Outcome: escalated" in debate.rationale


def test_import_directory_and_idempotent(store: TasteStore) -> None:
    first = import_steerdeck(store, FIXTURES)
    second = import_steerdeck(store, FIXTURES)
    assert {item.metadata.get("steerdeck_id") for item in first} >= {"dir-fallback01", "dir-auth02", "deb-duckdb"}
    assert second == []
    assert len(store.list_entries()) == len(first)
