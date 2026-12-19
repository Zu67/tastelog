"""Compile corrections into rules, hooks, and eval fixtures with idempotent markers."""

from __future__ import annotations

import json
from pathlib import Path

from tastelog.classifier import entry_slug
from tastelog.hooks import (
    CLAUDE_SETTINGS,
    CURSOR_HOOKS,
    TASTELOG_HOOK_CMD,
    guards_from_classifications,
    merge_claude_settings,
    merge_cursor_hooks,
    write_hook_script,
)
from tastelog.models import Artifact, Classification, CompileItem, CompilePlan, Correction, EvalFixture
from tastelog.providers import ClassificationProvider, get_provider
from tastelog.store import TasteStore
from tastelog.textutil import dump_yaml, load_yaml, read_text, upsert_html_block, write_text

CLAUDE_MD = "CLAUDE.md"
CURSOR_RULES = ".cursor/rules"
TASTE_HEADING = "## Taste (tastelog)"
INTRO = (
    "These entries were compiled by `tastelog compile --apply`. "
    "They are durable engineer taste: follow them unless a later entry explicitly supersedes them."
)


def compile_corrections(
    store: TasteStore,
    *,
    provider: ClassificationProvider | None = None,
    apply: bool = False,
    entry_ids: list[str] | None = None,
) -> CompilePlan:
    chosen = provider or get_provider()
    entries = store.list_entries()
    if entry_ids:
        wanted = set(entry_ids)
        entries = [entry for entry in entries if entry.id in wanted]
    items: list[CompileItem] = []
    classified: list[tuple[Correction, Classification, str]] = []
    for entry in entries:
        classification = chosen.classify(entry)
        slug = entry_slug(entry)
        classified.append((entry, classification, slug))
        artifacts = _entry_artifacts(store, entry, classification, slug)
        items.append(
            CompileItem(
                entry_id=entry.id,
                slug=slug,
                title=entry.title,
                primary=classification.kind,
                classification=classification,
                artifacts=artifacts,
            )
        )

    shared = _shared_artifacts(store, classified)
    plan = CompilePlan(provider=getattr(chosen, "name", "deterministic"), applied=False, items=items, shared=shared)
    if apply:
        _apply_plan(store, plan, classified)
        plan.applied = True
    return plan


def _entry_artifacts(store: TasteStore, entry: Correction, classification: Classification, slug: str) -> list[Artifact]:
    artifacts: list[Artifact] = []
    rule_body = _mdc_contents(entry, classification, slug)
    artifacts.append(
        Artifact(
            path=f"{CURSOR_RULES}/{slug}.mdc",
            kind="rule",
            content=rule_body,
            action="write",
        )
    )
    if _should_write_eval(entry, classification):
        fixture = _eval_fixture(entry, classification, slug)
        artifacts.append(
            Artifact(
                path=str(store.eval_path(slug).relative_to(store.root)),
                kind="eval",
                content=dump_yaml(fixture.to_dict()),
                action="write",
            )
        )
    return artifacts


def _shared_artifacts(
    store: TasteStore,
    classified: list[tuple[Correction, Classification, str]],
) -> list[Artifact]:
    artifacts: list[Artifact] = []
    claude_path = store.root / CLAUDE_MD
    existing = read_text(claude_path) if claude_path.exists() else _default_claude()
    updated = _merge_claude(existing, classified)
    artifacts.append(Artifact(path=CLAUDE_MD, kind="rule", content=updated, action="merge"))

    guard_items = [(slug, entry.title, entry.message, classification) for entry, classification, slug in classified]
    guards = guards_from_classifications(guard_items)
    if guards.guards:
        artifacts.append(
            Artifact(
                path=str((store.hooks_dir / "guards.yaml").relative_to(store.root)),
                kind="hook",
                content=dump_yaml(guards.to_dict()),
                action="write",
            )
        )
        artifacts.append(
            Artifact(
                path=str((store.hooks_dir / "guards.json").relative_to(store.root)),
                kind="hook",
                content=json.dumps(guards.to_dict(), indent=2) + "\n",
                action="write",
            )
        )
        artifacts.append(
            Artifact(
                path=str((store.hooks_dir / "pretooluse.py").relative_to(store.root)),
                kind="hook",
                content="",  # written from the canonical template
                action="write",
            )
        )
        claude_settings_path = store.root / CLAUDE_SETTINGS
        existing_claude = _load_json(claude_settings_path)
        artifacts.append(
            Artifact(
                path=CLAUDE_SETTINGS,
                kind="config",
                content=json.dumps(merge_claude_settings(existing_claude, TASTELOG_HOOK_CMD), indent=2) + "\n",
                action="merge",
            )
        )
        cursor_hooks_path = store.root / CURSOR_HOOKS
        existing_cursor = _load_json(cursor_hooks_path)
        artifacts.append(
            Artifact(
                path=CURSOR_HOOKS,
                kind="config",
                content=json.dumps(merge_cursor_hooks(existing_cursor, TASTELOG_HOOK_CMD), indent=2) + "\n",
                action="merge",
            )
        )
    return artifacts


def _apply_plan(
    store: TasteStore,
    plan: CompilePlan,
    classified: list[tuple[Correction, Classification, str]],
) -> None:
    store.ensure()
    (store.root / CURSOR_RULES).mkdir(parents=True, exist_ok=True)
    for item in plan.items:
        for artifact in item.artifacts:
            path = store.root / artifact.path
            if artifact.kind == "eval":
                data = load_yaml(artifact.content)
                if isinstance(data, dict):
                    store.save_eval(EvalFixture.from_dict(data))
                    continue
            write_text(path, artifact.content)
    for artifact in plan.shared:
        path = store.root / artifact.path
        if path.name == "pretooluse.py":
            write_hook_script(store)
            continue
        if artifact.path.endswith("guards.yaml") or artifact.path.endswith("guards.json"):
            write_text(path, artifact.content)
            continue
        write_text(path, artifact.content)


def _mdc_contents(entry: Correction, classification: Classification, slug: str) -> str:
    globs = classification.globs or entry.files
    glob_value = ", ".join(globs) if globs else "**/*"
    always = "true" if not globs else "false"
    lines = [
        "---",
        f"description: {entry.title}",
        f"globs: {glob_value}",
        f"alwaysApply: {always}",
        "---",
        "",
        f"<!-- tastelog:start:{slug} -->",
        f"# {entry.title}",
        "",
        classification.rule_text.strip(),
        "",
    ]
    if entry.rationale and entry.rationale.strip() not in classification.rule_text:
        lines.extend([f"**Why:** {entry.rationale.strip()}", ""])
    if entry.files:
        lines.append("**Scope:** " + ", ".join(f"`{path}`" for path in entry.files))
        lines.append("")
    lines.append(f"<!-- tastelog:end:{slug} -->")
    lines.append("")
    return "\n".join(lines)


def _eval_fixture(entry: Correction, classification: Classification, slug: str) -> EvalFixture:
    bad = entry.bad_diff or entry.diff
    good = entry.good_diff
    return EvalFixture(
        id=slug,
        title=entry.title,
        correction_id=entry.id,
        kind=classification.kind,
        globs=classification.globs or list(entry.files),
        bad_diff=bad,
        good_diff=good,
        forbidden_patterns=list(classification.forbidden_patterns),
        required_patterns=list(classification.required_patterns),
        protected_paths=list(classification.protected_paths or classification.forbidden_paths),
        forbidden_commands=list(classification.forbidden_commands),
    )


def _should_write_eval(entry: Correction, classification: Classification) -> bool:
    if classification.kind == "eval":
        return True
    if entry.bad_diff or entry.good_diff:
        return True
    return bool(
        classification.forbidden_patterns
        or classification.required_patterns
        or classification.protected_paths
        or classification.forbidden_commands
    )


def _default_claude() -> str:
    return "# Project\n\nAgent instructions for this repository.\n"


def _merge_claude(existing: str, classified: list[tuple[Correction, Classification, str]]) -> str:
    text = existing
    if TASTE_HEADING not in text:
        if text and not text.endswith("\n"):
            text += "\n"
        text += f"\n{TASTE_HEADING}\n\n{INTRO}\n"
    index_lines = []
    for entry, classification, _slug in classified:
        scope = f" (`{entry.files[0]}`)" if entry.files else ""
        index_lines.append(
            f"- **{entry.title}**{scope} → `{classification.kind}` — {entry.message.strip().rstrip('.')}."
        )
    text = upsert_html_block(text, "index", "\n".join(index_lines) if index_lines else "_No compiled taste yet._")
    for entry, classification, slug in classified:
        body = f"### {entry.title}\n\n{classification.rule_text.strip()}\n"
        if entry.files:
            body += "\nScope: " + ", ".join(f"`{path}`" for path in entry.files) + "\n"
        text = upsert_html_block(text, slug, body)
    return text


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
