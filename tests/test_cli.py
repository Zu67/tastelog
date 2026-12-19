from __future__ import annotations

import json
from pathlib import Path

from tastelog.cli import main


def test_record_and_list_json(tmp_path: Path, capsys) -> None:
    code = main(
        [
            "--dir",
            str(tmp_path),
            "--json",
            "record",
            "--title",
            "Never add a silent fallback",
            "--message",
            "never add a silent fallback here",
            "--file",
            "src/ingest.py",
            "--source",
            "manual",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["entry"]["title"].startswith("Never")
    code = main(["--dir", str(tmp_path), "--json", "list"])
    listed = json.loads(capsys.readouterr().out)
    assert listed["entries"][0]["id"] == payload["entry"]["id"]


def test_compile_json_dry_run_and_apply(tmp_path: Path, capsys) -> None:
    main(
        [
            "--dir",
            str(tmp_path),
            "record",
            "--title",
            "Do not touch the auth layer",
            "--message",
            "do not touch auth layer",
            "--file",
            "src/auth/tokens.py",
        ]
    )
    capsys.readouterr()
    code = main(["--dir", str(tmp_path), "--json", "compile"])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["applied"] is False
    assert plan["items"][0]["primary"] == "hook"
    code = main(["--dir", str(tmp_path), "--json", "compile", "--apply"])
    applied = json.loads(capsys.readouterr().out)
    assert applied["applied"] is True
    assert (tmp_path / "CLAUDE.md").exists()


def test_import_steerdeck_json(tmp_path: Path, capsys) -> None:
    fixture = Path(__file__).parent / "fixtures" / "steerdeck" / "settled.jsonl"
    code = main(["--dir", str(tmp_path), "--json", "import-steerdeck", str(fixture)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["imported"] == 2


def test_eval_and_check_diff_json(tmp_path: Path, capsys) -> None:
    from helpers import FALLBACK_BAD, FALLBACK_GOOD

    bad = tmp_path / "bad.diff"
    good = tmp_path / "good.diff"
    bad.write_text(FALLBACK_BAD, encoding="utf-8")
    good.write_text(FALLBACK_GOOD, encoding="utf-8")
    main(
        [
            "--dir",
            str(tmp_path),
            "record",
            "--title",
            "Never add a silent fallback",
            "--message",
            "never add a silent fallback here",
            "--file",
            "src/ingest.py",
            "--bad-diff-file",
            str(bad),
            "--good-diff-file",
            str(good),
        ]
    )
    capsys.readouterr()
    main(["--dir", str(tmp_path), "compile", "--apply"])
    capsys.readouterr()
    code = main(["--dir", str(tmp_path), "--json", "eval"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["passed"] is True
    assert payload["caught"] == payload["bad_total"] == 1
    live = tmp_path / "live.diff"
    live.write_text(bad.read_text(encoding="utf-8"), encoding="utf-8")
    code = main(["--dir", str(tmp_path), "--json", "check-diff", "--diff", str(live)])
    checked = json.loads(capsys.readouterr().out)
    assert code == 1
    assert any(item["label"] == "live" and item["caught"] for item in checked["results"])


def test_json_and_dir_after_subcommand(tmp_path: Path, capsys) -> None:
    code = main(
        [
            "record",
            "--dir",
            str(tmp_path),
            "--json",
            "--title",
            "Do not touch the auth layer",
            "--message",
            "do not touch auth layer",
            "--file",
            "src/auth/tokens.py",
        ]
    )
    assert code == 0
    recorded = json.loads(capsys.readouterr().out)
    assert recorded["entry"]["title"].startswith("Do not touch")

    code = main(["list", "--dir", str(tmp_path), "--json"])
    assert code == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["entries"][0]["id"] == recorded["entry"]["id"]

    code = main(["compile", "--dir", str(tmp_path), "--json"])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["applied"] is False
    assert plan["items"][0]["primary"] == "hook"

    main(["compile", "--dir", str(tmp_path), "--apply"])
    capsys.readouterr()
    code = main(["eval", "--dir", str(tmp_path), "--json"])
    assert code == 0
    evaluation = json.loads(capsys.readouterr().out)
    assert "passed" in evaluation

    live = tmp_path / "live.diff"
    live.write_text(
        "--- a/src/auth/tokens.py\n+++ b/src/auth/tokens.py\n@@ -1 +1,2 @@\n+ttl = 1\n",
        encoding="utf-8",
    )
    code = main(["check-diff", "--dir", str(tmp_path), "--json", "--diff", str(live)])
    checked = json.loads(capsys.readouterr().out)
    assert code == 1
    assert any(item["label"] == "live" and item["caught"] for item in checked["results"])


def test_hook_print_config(capsys) -> None:
    code = main(["hook", "print-config"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert "PreToolUse" in json.dumps(payload["claude"])
    assert "preToolUse" in json.dumps(payload["cursor"])
