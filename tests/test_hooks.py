from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from helpers import seed_three
from tastelog.compiler import compile_corrections
from tastelog.hooks import (
    TASTELOG_HOOK_CMD,
    evaluate_event,
    hook_config_claude,
    hook_config_cursor,
    merge_claude_settings,
    merge_cursor_hooks,
    run_pretooluse_stdio,
)
from tastelog.models import Guard, GuardSet
from tastelog.store import TasteStore


def test_hook_denies_silent_fallback_and_auth(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    guards = store.load_guards()
    denied = evaluate_event(
        {
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "src/ingest.py",
                "new_string": "except Exception:\n    return pd.DataFrame()\n",
            },
        },
        guards,
    )
    assert denied.allow is False
    assert "tastelog:" in denied.reason

    auth = evaluate_event(
        {
            "tool_name": "Write",
            "tool_input": {"file_path": "src/auth/tokens.py", "contents": "ttl = 1\n"},
        },
        guards,
    )
    assert auth.allow is False

    ok = evaluate_event(
        {
            "tool_name": "Edit",
            "tool_input": {"file_path": "src/billing/usage.py", "new_string": "log_usage()\n"},
        },
        guards,
    )
    assert ok.allow is True


def test_generated_script_execution(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    script = store.hooks_dir / "pretooluse.py"
    event = json.dumps(
        {
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "src/ingest.py",
                "new_string": "return pd.DataFrame()\n",
            },
        }
    )
    result = subprocess.run(
        [sys.executable, str(script)],
        input=event,
        cwd=store.root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["permission"] == "deny"
    assert payload["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_run_pretooluse_stdio_allows_clean_edit(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    text, code = run_pretooluse_stdio(
        json.dumps(
            {
                "cwd": str(store.root),
                "tool_name": "Edit",
                "tool_input": {"file_path": "README.md", "new_string": "hello\n"},
            }
        ),
        store=store,
    )
    assert code == 0
    assert json.loads(text)["permission"] == "allow"


def test_merge_hook_configs_idempotent() -> None:
    first = merge_claude_settings(None)
    second = merge_claude_settings(first)
    assert first == second
    assert TASTELOG_HOOK_CMD in json.dumps(second)
    cursor = merge_cursor_hooks(merge_cursor_hooks(None))
    assert json.dumps(cursor).count(TASTELOG_HOOK_CMD) == 1
    assert hook_config_claude()["hooks"]["PreToolUse"]
    assert hook_config_cursor()["hooks"]["preToolUse"]


def test_forbidden_command_guard() -> None:
    guards = GuardSet(
        guards=[
            Guard(
                slug="no-force",
                title="No force push",
                message="do not force-push",
                forbidden_commands=[r"git\s+push\s+.*--force"],
            )
        ]
    )
    denied = evaluate_event(
        {"tool_name": "Bash", "tool_input": {"command": "git push origin main --force"}},
        guards,
    )
    assert denied.allow is False
    allowed = evaluate_event(
        {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}},
        guards,
    )
    assert allowed.allow is True


def test_hook_script_written_under_tastelog(store: TasteStore, tmp_path: Path) -> None:
    _ = tmp_path
    seed_three(store)
    compile_corrections(store, apply=True)
    settings = json.loads((store.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hooks = json.loads((store.root / ".cursor" / "hooks.json").read_text(encoding="utf-8"))
    assert TASTELOG_HOOK_CMD in json.dumps(settings)
    assert TASTELOG_HOOK_CMD in json.dumps(hooks)
