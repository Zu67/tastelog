"""tastelog command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tastelog import __version__
from tastelog.capture import read_optional_file, record_correction
from tastelog.compiler import compile_corrections
from tastelog.demo import run_demo
from tastelog.evals import check_diff, read_git_diff, render_eval_table, run_evals
from tastelog.hooks import hook_config_claude, hook_config_cursor, run_pretooluse_stdio
from tastelog.import_steerdeck import import_steerdeck
from tastelog.providers import get_provider
from tastelog.store import TasteStore, find_workspace
from tastelog.textutil import render_table


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    """Accept --json/--dir before or after the subcommand.

    ``default=SUPPRESS`` so a subparser default does not clobber a parent value
    (e.g. ``tastelog --dir ./repo list``).
    """
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Machine-readable JSON on stdout",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=argparse.SUPPRESS,
        help="Workspace root (defaults to cwd / repo root)",
    )


def _flag_json(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False))


def _flag_dir(args: argparse.Namespace) -> Path | None:
    value = getattr(args, "dir", None)
    return Path(value) if value is not None else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tastelog",
        description="Capture engineer corrections to coding agents and compile them into rules, hooks, and evals.",
    )
    parser.add_argument("--version", action="version", version=f"tastelog {__version__}")
    _add_common_flags(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    record_p = sub.add_parser("record", help="Record a correction into .tastelog/entries/")
    _add_common_flags(record_p)
    record_p.add_argument("--title", required=True)
    record_p.add_argument("--message", required=True)
    record_p.add_argument("--rationale", default="")
    record_p.add_argument("--source", default="manual", choices=["manual", "steerdeck", "pr-review", "hook"])
    record_p.add_argument("--file", action="append", default=[], dest="files")
    record_p.add_argument("--diff-file", type=Path, default=None)
    record_p.add_argument("--snippet", default="")
    record_p.add_argument("--snippet-file", type=Path, default=None)
    record_p.add_argument("--bad-diff-file", type=Path, default=None)
    record_p.add_argument("--good-diff-file", type=Path, default=None)
    record_p.add_argument("--tag", action="append", default=[], dest="tags")
    record_p.add_argument("--id", dest="entry_id", default=None)

    import_p = sub.add_parser("import-steerdeck", help="Import settled steerdeck inbox/log JSONL into entries")
    _add_common_flags(import_p)
    import_p.add_argument("path", type=Path)

    compile_p = sub.add_parser("compile", help="Classify corrections and emit the cheapest durable enforcement")
    _add_common_flags(compile_p)
    compile_p.add_argument("--dry-run", action="store_true", help="Print the plan without writing (default)")
    compile_p.add_argument("--apply", action="store_true", help="Write rules, hooks, and evals idempotently")
    compile_p.add_argument("--provider", default=None, help="deterministic | openai | anthropic")
    compile_p.add_argument("--entry", action="append", default=[], dest="entries")

    eval_p = sub.add_parser("eval", help="Replay recorded bad/good diffs and report catch rate")
    _add_common_flags(eval_p)

    check_p = sub.add_parser("check-diff", help="Check a live git diff against compiled evals and hooks")
    _add_common_flags(check_p)
    check_p.add_argument("--diff", type=Path, default=None, help="Diff file, or - for stdin")

    demo_p = sub.add_parser("demo", help="End-to-end before/after demo in a temp directory")
    _add_common_flags(demo_p)

    list_p = sub.add_parser("list", help="List recorded corrections")
    _add_common_flags(list_p)

    hook_p = sub.add_parser("hook", help="PreToolUse hook helper")
    _add_common_flags(hook_p)
    hook_sub = hook_p.add_subparsers(dest="hook_command", required=True)
    hook_pre = hook_sub.add_parser("pretooluse", help="Read a hook event on stdin and allow or deny")
    _add_common_flags(hook_pre)
    hook_cfg = hook_sub.add_parser("print-config", help="Print Claude Code and Cursor hook snippets")
    _add_common_flags(hook_cfg)
    hook_cfg.add_argument("--claude", action="store_true")
    hook_cfg.add_argument("--cursor", action="store_true")

    args = parser.parse_args(argv)
    as_json = _flag_json(args)
    if args.command == "demo":
        try:
            run_demo(_flag_dir(args), as_json=as_json)
        except SystemExit as exc:
            return int(exc.code or 1)
        return 0
    if args.command == "hook":
        return cmd_hook(args, as_json)

    root = find_workspace(_flag_dir(args))
    store = TasteStore(root)
    if args.command == "record":
        return cmd_record(args, store, as_json)
    if args.command == "import-steerdeck":
        return cmd_import(args, store, as_json)
    if args.command == "compile":
        return cmd_compile(args, store, as_json)
    if args.command == "eval":
        return cmd_eval(store, as_json)
    if args.command == "check-diff":
        return cmd_check_diff(args, store, as_json)
    if args.command == "list":
        return cmd_list(store, as_json)
    parser.error("unknown command")
    return 2


def cmd_record(args: argparse.Namespace, store: TasteStore, as_json: bool) -> int:
    entry = record_correction(
        store,
        title=args.title,
        message=args.message,
        rationale=args.rationale,
        source=args.source,
        files=args.files,
        diff=read_optional_file(args.diff_file),
        snippet=args.snippet or read_optional_file(args.snippet_file),
        bad_diff=read_optional_file(args.bad_diff_file),
        good_diff=read_optional_file(args.good_diff_file),
        tags=args.tags,
        entry_id=args.entry_id,
    )
    payload = {"entry": entry.to_dict(), "path": str(store.entry_path(entry.id))}
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"recorded {entry.id} -> {payload['path']}")
    return 0


def cmd_import(args: argparse.Namespace, store: TasteStore, as_json: bool) -> int:
    imported = import_steerdeck(store, args.path)
    payload = {"imported": len(imported), "ids": [item.id for item in imported]}
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        if not imported:
            print("No new steerdeck corrections imported.")
            return 0
        print(f"imported {len(imported)} correction(s):")
        for item in imported:
            print(f"  {item.id}: {item.title}")
    return 0


def cmd_compile(args: argparse.Namespace, store: TasteStore, as_json: bool) -> int:
    provider = get_provider(args.provider)
    apply = bool(args.apply) and not args.dry_run
    plan = compile_corrections(store, provider=provider, apply=apply, entry_ids=args.entries or None)
    if as_json:
        print(json.dumps(plan.to_dict(), indent=2))
        return 0
    mode = "apply" if plan.applied else "dry-run"
    print(f"tastelog compile ({mode})  provider={plan.provider}")
    if not plan.items:
        print("No corrections recorded. Use `tastelog record` or `tastelog import-steerdeck`.")
        return 0
    rows = [[item.entry_id, item.primary, f"{item.classification.confidence:.2f}", item.title] for item in plan.items]
    print(render_table(["id", "kind", "conf", "title"], rows))
    print()
    print("artifacts:")
    for artifact in plan.all_artifacts():
        print(f"  {artifact.action:5}  {artifact.path}")
    if not plan.applied:
        print("\nRe-run with `--apply` to write files. Markers keep repeats from duplicating.")
    return 0


def cmd_eval(store: TasteStore, as_json: bool) -> int:
    run = run_evals(store)
    if as_json:
        print(json.dumps(run.to_dict(), indent=2))
    else:
        print(render_eval_table(run))
    return 0 if run.passed else 1


def cmd_check_diff(args: argparse.Namespace, store: TasteStore, as_json: bool) -> int:
    diff = read_git_diff(store.root, args.diff)
    run = check_diff(store, diff)
    if as_json:
        payload = run.to_dict()
        payload["diff_empty"] = not bool(diff.strip())
        print(json.dumps(payload, indent=2))
    else:
        if not diff.strip():
            print("No diff to check.")
            return 0
        print(render_eval_table(run))
    live_failed = any(item.label == "live" and item.caught for item in run.results)
    return 1 if live_failed else 0


def cmd_list(store: TasteStore, as_json: bool) -> int:
    entries = store.list_entries()
    if as_json:
        print(json.dumps({"entries": [item.to_dict() for item in entries]}, indent=2))
        return 0
    if not entries:
        print("No corrections recorded.")
        return 0
    rows = [[item.id, item.source, item.title] for item in entries]
    print(render_table(["id", "source", "title"], rows))
    return 0


def cmd_hook(args: argparse.Namespace, as_json: bool) -> int:
    if args.hook_command == "print-config":
        payload = {"claude": hook_config_claude(), "cursor": hook_config_cursor()}
        if args.claude and not args.cursor:
            payload = payload["claude"]
        elif args.cursor and not args.claude:
            payload = payload["cursor"]
        print(json.dumps(payload, indent=2))
        return 0
    text, code = run_pretooluse_stdio(sys.stdin.read())
    if text:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return code
