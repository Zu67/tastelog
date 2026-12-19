from __future__ import annotations

import json
from pathlib import Path

from tastelog.cli import main
from tastelog.demo import run_demo


def test_demo_catches_all_bad_diffs(tmp_path: Path) -> None:
    payload = run_demo(tmp_path / "demo", as_json=True)
    assert payload["passed"] is True
    assert payload["eval"]["caught"] == payload["eval"]["bad_total"] == 3
    assert payload["eval"]["good_passed"] == payload["eval"]["good_total"] == 3
    assert (tmp_path / "demo" / "CLAUDE.md").exists()
    assert list((tmp_path / "demo" / ".cursor" / "rules").glob("*.mdc"))
    assert (tmp_path / "demo" / ".tastelog" / "hooks" / "pretooluse.py").exists()
    assert list((tmp_path / "demo" / ".tastelog" / "evals").glob("*.yaml"))


def test_demo_cli_json(tmp_path: Path, capsys) -> None:
    code = main(["--json", "demo", "--dir", str(tmp_path / "cli-demo")])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    kinds = {item["primary"] for item in payload["compile"]["items"]}
    assert "hook" in kinds
    assert "eval" in kinds


def test_demo_json_flag_after_subcommand(tmp_path: Path, capsys) -> None:
    code = main(["demo", "--json", "--dir", str(tmp_path / "post-flag-demo")])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert payload["eval"]["caught"] == payload["eval"]["bad_total"] == 3
    assert payload["eval"]["good_passed"] == payload["eval"]["good_total"] == 3
