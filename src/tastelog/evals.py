"""Regression eval runner and live `git diff` checking."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from tastelog.hooks import evaluate_diff
from tastelog.models import EvalFixture, EvalRun, ScenarioResult, Violation
from tastelog.store import TasteStore
from tastelog.textutil import added_text, path_is_under, path_matches, paths_from_diff, render_table


def run_evals(store: TasteStore, *, live_diff: str | None = None) -> EvalRun:
    fixtures = store.list_evals()
    guards = store.load_guards()
    results: list[ScenarioResult] = []
    for fixture in fixtures:
        if fixture.bad_diff:
            results.append(_scenario(fixture, fixture.bad_diff, "bad", guards, scenario=True))
        if fixture.good_diff:
            results.append(_scenario(fixture, fixture.good_diff, "good", guards, scenario=True))
    if live_diff is not None:
        for fixture in fixtures:
            if not _applies(fixture, live_diff):
                continue
            results.append(_scenario(fixture, live_diff, "live", guards, scenario=False))
    passed = all(item.ok for item in results) if results else True
    if live_diff is not None and not fixtures:
        passed = True
    return EvalRun(results=results, passed=passed)


def check_diff(store: TasteStore, diff: str) -> EvalRun:
    return run_evals(store, live_diff=diff)


def read_git_diff(root: Path, diff_file: Path | None = None) -> str:
    if diff_file:
        if str(diff_file) == "-":
            import sys

            return sys.stdin.read()
        return diff_file.read_text(encoding="utf-8")
    try:
        captured = subprocess.run(
            ["git", "diff", "HEAD"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return ""
    if captured.returncode != 0:
        return captured.stdout or ""
    return captured.stdout


def render_eval_table(run: EvalRun) -> str:
    rows: list[list[str]] = []
    by_slug: dict[str, dict[str, ScenarioResult]] = {}
    live_rows: list[ScenarioResult] = []
    for item in run.results:
        if item.label == "live":
            live_rows.append(item)
            continue
        by_slug.setdefault(item.slug, {})[item.label] = item
    for slug, pair in by_slug.items():
        bad = pair.get("bad")
        good = pair.get("good")
        rows.append(
            [
                slug,
                _label(bad, expect_catch=True) if bad else "—",
                _label(good, expect_catch=False) if good else "—",
            ]
        )
    table = render_table(["slug", "bad", "good"], rows) if rows else "No eval fixtures found."
    summary = _summary(run)
    lines = [table, "", summary]
    if live_rows:
        live_table = render_table(
            ["slug", "live"],
            [[item.slug, "VIOLATION" if item.caught else "clean"] for item in live_rows],
        )
        lines.extend(["", live_table])
    return "\n".join(lines)


def violations_for(fixture: EvalFixture, diff: str, *, scenario: bool) -> list[Violation]:
    added = added_text(diff)
    haystack = f"{diff}\n{added}"
    paths = paths_from_diff(diff)
    found: list[Violation] = []
    for path in paths:
        if fixture.protected_paths and (
            path_is_under(path, fixture.protected_paths) or path_matches(path, fixture.protected_paths)
        ):
            found.append(Violation("protected_path", f"diff touches protected path `{path}`", path))
    for pattern in fixture.forbidden_patterns:
        if _search(pattern, added) or _search(pattern, haystack):
            found.append(Violation("forbidden_pattern", pattern))
    for pattern in fixture.forbidden_commands:
        if _search(pattern, added) or _search(pattern, haystack):
            found.append(Violation("forbidden_command", pattern))
    if scenario or _should_enforce_required(fixture, added, found, haystack):
        target = added or haystack
        for pattern in fixture.required_patterns:
            if not _search(pattern, target):
                found.append(Violation("required_pattern", f"missing `{pattern}`"))
    return found


def _scenario(fixture: EvalFixture, diff: str, label: str, guards, *, scenario: bool) -> ScenarioResult:
    violations = violations_for(fixture, diff, scenario=scenario)
    if guards.guards:
        decision = evaluate_diff(diff, guards)
        if not decision.allow:
            violations.append(Violation("hook", decision.reason))
    return ScenarioResult(
        slug=fixture.id,
        label=label,  # type: ignore[arg-type]
        caught=bool(violations),
        violations=violations,
    )


def _applies(fixture: EvalFixture, diff: str) -> bool:
    paths = paths_from_diff(diff)
    if fixture.protected_paths and any(
        path_is_under(path, fixture.protected_paths) or path_matches(path, fixture.protected_paths) for path in paths
    ):
        return True
    scopes = fixture.globs
    if scopes:
        return any(path_matches(path, scopes) for path in paths)
    return bool(paths or diff.strip())


_DDL_RE = re.compile(r"ADD\s+COLUMN|CREATE\s+TABLE|ALTER\s+TABLE", re.I)


def _should_enforce_required(fixture: EvalFixture, added: str, current: list[Violation], haystack: str) -> bool:
    if not fixture.required_patterns:
        return False
    if fixture.forbidden_patterns or fixture.forbidden_commands:
        return any(item.code.startswith("forbidden") for item in current)
    if added.strip():
        return True
    return _DDL_RE.search(haystack) is not None


def _search(pattern: str, text: str) -> bool:
    try:
        return re.search(pattern, text, re.MULTILINE | re.IGNORECASE) is not None
    except re.error:
        return pattern.lower() in text.lower()


def _label(result: ScenarioResult, *, expect_catch: bool) -> str:
    if expect_catch:
        return "CATCH" if result.ok else "MISS"
    return "PASS" if result.ok else "FAIL"


def _summary(run: EvalRun) -> str:
    data = run.to_dict()
    parts = []
    if data["bad_total"]:
        parts.append(f"{data['caught']}/{data['bad_total']} bad diffs caught")
    if data["good_total"]:
        parts.append(f"{data['good_passed']}/{data['good_total']} good diffs passed")
    if data["live_violations"]:
        parts.append(f"{data['live_violations']} live violation(s)")
    if not parts:
        parts.append("No eval scenarios ran.")
    status = "PASS" if run.passed else "FAIL"
    return f"{status}: " + ", ".join(parts) + "."
