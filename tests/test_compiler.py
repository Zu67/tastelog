from __future__ import annotations

from helpers import seed_three
from tastelog.compiler import compile_corrections
from tastelog.store import TasteStore
from tastelog.textutil import read_text


def test_dry_run_does_not_write(store: TasteStore) -> None:
    seed_three(store)
    plan = compile_corrections(store, apply=False)
    assert plan.applied is False
    assert plan.items
    assert not (store.root / "CLAUDE.md").exists()
    assert not (store.root / ".cursor" / "rules").exists()


def test_apply_writes_rules_hooks_evals(store: TasteStore) -> None:
    seed_three(store)
    plan = compile_corrections(store, apply=True)
    assert plan.applied is True
    kinds = {item.primary for item in plan.items}
    assert "hook" in kinds
    assert "eval" in kinds
    claude = read_text(store.root / "CLAUDE.md")
    assert "tastelog:start:index" in claude
    assert "Never add a silent fallback" in claude
    rules = list((store.root / ".cursor" / "rules").glob("*.mdc"))
    assert rules
    assert any("globs:" in read_text(path) for path in rules)
    assert (store.hooks_dir / "guards.yaml").exists()
    assert (store.hooks_dir / "guards.json").exists()
    assert (store.hooks_dir / "pretooluse.py").exists()
    assert (store.root / ".claude" / "settings.json").exists()
    assert (store.root / ".cursor" / "hooks.json").exists()
    assert store.list_evals()


def test_apply_is_idempotent(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)

    def snapshot() -> dict[str, str]:
        files: dict[str, str] = {}
        for path in store.root.rglob("*"):
            if path.is_file():
                files[str(path.relative_to(store.root))] = read_text(path)
        return files

    before = snapshot()
    compile_corrections(store, apply=True)
    compile_corrections(store, apply=True)
    after = snapshot()
    assert before == after
    claude = after["CLAUDE.md"]
    assert claude.count("tastelog:start:index -->") == 1
    assert claude.count("Never add a silent fallback") == claude.count(
        "### Never add a silent fallback"
    ) + claude.count("- **Never add a silent fallback**")


def test_json_plan_shape(store: TasteStore) -> None:
    seed_three(store)
    plan = compile_corrections(store, apply=False)
    payload = plan.to_dict()
    assert payload["provider"] == "deterministic"
    assert payload["applied"] is False
    assert payload["artifact_count"] >= 3
    assert payload["items"][0]["classification"]["kind"] in {"rule", "hook", "eval"}
