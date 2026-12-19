from __future__ import annotations

from tastelog.capture import record_correction
from tastelog.classifier import classify_heuristic
from tastelog.models import Correction
from tastelog.providers import LLMProvider, get_provider
from tastelog.store import TasteStore


def test_silent_fallback_is_hook() -> None:
    entry = Correction(
        id="a",
        title="Never add a silent fallback",
        message="never add a silent fallback here",
        rationale="Empty DataFrame hides ingest failures.",
        files=["src/ingest.py"],
        snippet="except Exception:\n    return pd.DataFrame()",
    )
    result = classify_heuristic(entry)
    assert result.kind == "hook"
    assert result.forbidden_patterns
    assert result.confidence >= 0.5


def test_auth_layer_is_hook() -> None:
    entry = Correction(
        id="b",
        title="Do not touch the auth layer",
        message="do not touch auth layer",
        files=["src/auth/tokens.py"],
    )
    result = classify_heuristic(entry)
    assert result.kind == "hook"
    assert any("auth" in path for path in result.protected_paths + result.forbidden_paths)


def test_unindexed_migration_is_eval() -> None:
    entry = Correction(
        id="c",
        title="Index new foreign keys in migrations",
        message="unindexed migration on orders.user_id will table-scan production",
        files=["migrations/0042_orders_user_id.sql"],
        bad_diff="ADD COLUMN",
        good_diff="CREATE INDEX",
    )
    result = classify_heuristic(entry)
    assert result.kind == "eval"
    assert result.required_patterns


def test_taste_preference_is_rule() -> None:
    entry = Correction(
        id="d",
        title="Always use DuckDB for local tests",
        message="always use DuckDB for local tests",
        rationale="SQLite silently disagrees on timestamps.",
    )
    result = classify_heuristic(entry)
    assert result.kind in {"rule", "eval", "hook"}
    assert result.required_patterns or result.forbidden_patterns or result.kind == "rule"


def test_wrong_abstraction_is_rule() -> None:
    entry = Correction(
        id="e",
        title="Wrong abstraction boundary",
        message="wrong abstraction boundary; keep billing out of the ingest adapter",
        rationale="Prefer a convention: ingest maps rows, billing owns invoices.",
    )
    result = classify_heuristic(entry)
    assert result.kind == "rule"


def test_provider_default_is_deterministic() -> None:
    assert get_provider().name == "deterministic"
    assert get_provider("heuristic").name == "deterministic"


def test_llm_provider_merges_json_and_falls_back() -> None:
    entry = Correction(id="f", title="x", message="never add a silent fallback here")

    def poster(_instruction: str) -> str:
        return '{"kind": "hook", "confidence": 0.8, "reasons": ["llm"], "rule_text": "no fallback"}'

    result = LLMProvider("openai", poster=poster).classify(entry)
    assert result.kind == "hook"
    assert result.provider == "openai"
    assert result.rule_text == "no fallback"

    def boom(_instruction: str) -> str:
        raise RuntimeError("no network")

    fallback = LLMProvider("anthropic", poster=boom).classify(entry)
    assert fallback.kind == "hook"
    assert "deterministic" in fallback.provider


def test_record_then_classify(store: TasteStore) -> None:
    entry = record_correction(
        store,
        title="Do not run git push --force",
        message="forbidden command: do not run git push --force",
        source="hook",
    )
    result = classify_heuristic(entry)
    assert result.kind == "hook"
    assert result.forbidden_commands
