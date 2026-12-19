from __future__ import annotations

from tastelog.capture import record_correction
from tastelog.store import TasteStore
from tastelog.textutil import load_yaml, read_text


def test_record_writes_git_friendly_yaml(store: TasteStore) -> None:
    entry = record_correction(
        store,
        title="Never add a silent fallback",
        message="never add a silent fallback here",
        rationale="Empty DataFrame hides failures.",
        source="manual",
        files=["src/ingest.py"],
        snippet="except Exception:\n    return pd.DataFrame()",
        tags=["ingest"],
    )
    path = store.entry_path(entry.id)
    assert path.exists()
    payload = load_yaml(read_text(path))
    assert payload["title"] == "Never add a silent fallback"
    assert payload["source"] == "manual"
    assert payload["files"] == ["src/ingest.py"]
    assert "return pd.DataFrame()" in payload["snippet"]
    assert "\n" in read_text(path)


def test_record_requires_title_and_message(store: TasteStore) -> None:
    try:
        record_correction(store, title="", message="x")
        raise AssertionError("expected failure")
    except ValueError:
        pass
    try:
        record_correction(store, title="x", message="")
        raise AssertionError("expected failure")
    except ValueError:
        pass


def test_record_rejects_unknown_source(store: TasteStore) -> None:
    try:
        record_correction(store, title="x", message="y", source="telegram")
        raise AssertionError("expected failure")
    except ValueError as exc:
        assert "source" in str(exc)


def test_record_unique_ids(store: TasteStore) -> None:
    first = record_correction(store, title="Same title", message="one")
    second = record_correction(store, title="Same title", message="two")
    assert first.id != second.id
    assert len(store.list_entries()) == 2


def test_record_round_trip(store: TasteStore) -> None:
    original = record_correction(
        store,
        title="Wrong abstraction boundary",
        message="wrong abstraction boundary",
        source="pr-review",
        files=["src/billing/usage.py"],
        diff="--- a/x\n+++ b/x\n",
        bad_diff="bad",
        good_diff="good",
        metadata={"pr": "12"},
    )
    loaded = store.load_entry(original.id)
    assert loaded.title == original.title
    assert loaded.source == "pr-review"
    assert loaded.metadata["pr"] == "12"
    assert loaded.bad_diff == "bad"
