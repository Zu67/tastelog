"""Deterministic local classifier: cheapest durable enforcement form."""

from __future__ import annotations

import re
from collections.abc import Iterable

from tastelog.models import Classification, Correction, Kind
from tastelog.textutil import normalize_path, slugify

HOOK_PATH_HINTS = (
    "do not touch",
    "don't touch",
    "dont touch",
    "leave auth",
    "auth layer",
    "protected path",
    "forbidden path",
    "do not modify",
    "don't modify",
    "do not edit",
    "don't edit",
    "hands off",
    "out of scope",
)
HOOK_FALLBACK_HINTS = (
    "silent fallback",
    "empty dataframe",
    "except pass",
    "swallow",
    "don't add a fallback",
    "do not add a fallback",
    "never add a fallback",
    "no fallback",
    "fail the load",
    "don't swallow",
)
HOOK_COMMAND_HINTS = (
    "forbidden command",
    "do not run",
    "don't run",
    "force push",
    "rm -rf",
    "drop database",
    "git push --force",
    "npm install",
)
EVAL_HINTS = (
    "migration",
    "unindexed",
    "create index",
    "foreign key",
    "concurrent index",
    "regression",
    "table scan",
    "missing index",
    "alembic",
    "schema change",
)
RULE_HINTS = (
    "always use",
    "prefer",
    "abstraction",
    "convention",
    "duckdb",
    "layer",
    "boundary",
    "style",
    "taste",
)
HARD_MODALS = ("never", "do not", "don't", "must not", "forbidden", "hard invariant")

FALLBACK_PATTERNS = [
    r"except\s+Exception\s*:\s*pass",
    r"except\s+Exception\s*:\s*\n\s*pass",
    r"except\s+Exception[\s\S]{0,120}DataFrame\(\)",
    r"return\s+pd\.DataFrame\(\)",
    r"except\s+\w+\s*:\s*return\s+\[\]",
]
MIGRATION_REQUIRED = [r"CREATE\s+INDEX"]
DUCKDB_REQUIRED = [r"(?i)duckdb"]
DUCKDB_FORBIDDEN = [r"(?i)sqlite"]
AUTH_PATHS = ["src/auth", "auth/"]

_PATH_RE = re.compile(r"(?:^|[\s`\"'(])((?:[\w.-]+/)+[\w.-]+(?:\.\w+)?)")
_FILE_RE = re.compile(r"(?:^|[\s`\"'(])([\w./-]+\.(?:py|ts|tsx|js|sql|md|yml|yaml|json))")


def classify_heuristic(entry: Correction) -> Classification:
    blob = _blob(entry)
    scores: dict[Kind, float] = {"hook": 0.0, "eval": 0.0, "rule": 0.15}
    reasons: list[str] = []

    hook_path = _hits(blob, HOOK_PATH_HINTS)
    hook_fallback = _hits(blob, HOOK_FALLBACK_HINTS)
    hook_command = _hits(blob, HOOK_COMMAND_HINTS)
    eval_hits = _hits(blob, EVAL_HINTS)
    rule_hits = _hits(blob, RULE_HINTS)
    hard = _hits(blob, HARD_MODALS)

    if hook_path:
        scores["hook"] += 0.55
        reasons.append(f"Protected-path language: {', '.join(hook_path[:3])}.")
    if hook_fallback:
        scores["hook"] += 0.55
        reasons.append(f"Silent-fallback invariant: {', '.join(hook_fallback[:3])}.")
    if hook_command:
        scores["hook"] += 0.4
        reasons.append(f"Forbidden-command invariant: {', '.join(hook_command[:3])}.")
    if hard and (hook_path or hook_fallback or hook_command):
        scores["hook"] += 0.15
    if eval_hits:
        scores["eval"] += 0.5
        reasons.append(f"Regression-shaped correction: {', '.join(eval_hits[:3])}.")
    if entry.bad_diff or entry.good_diff or (entry.diff and eval_hits):
        scores["eval"] += 0.2
        reasons.append("Replayable bad/good diff is available.")
    if rule_hits:
        scores["rule"] += 0.35
        reasons.append(f"Taste/convention language: {', '.join(rule_hits[:3])}.")
    if not reasons:
        reasons.append("No hard invariant detected; a concise repo rule is the cheapest durable form.")

    kind = max(scores, key=lambda item: scores[item])
    globs = _globs(entry)
    forbidden_paths, protected_paths = _paths(entry, blob, hook_path)
    forbidden_patterns = _forbidden_patterns(entry, blob, hook_fallback, eval_hits, rule_hits)
    required_patterns = _required_patterns(entry, blob, eval_hits, rule_hits)
    forbidden_commands = _commands(blob, hook_command)
    if kind == "hook" and not (forbidden_paths or forbidden_patterns or forbidden_commands or protected_paths):
        kind = "eval" if scores["eval"] >= scores["rule"] else "rule"
        reasons.append("Hook selected but no mechanical guard could be derived; falling back.")
    if kind == "eval" and not (
        entry.bad_diff or entry.good_diff or forbidden_patterns or required_patterns or protected_paths
    ):
        kind = "rule"
        reasons.append("Eval selected but no replay fixture could be derived; falling back to a rule.")

    rule_text = _rule_text(entry)
    hook_message = entry.message.strip() or rule_text
    return Classification(
        kind=kind,
        confidence=round(min(0.99, max(0.35, scores[kind])), 2),
        reasons=reasons,
        globs=globs,
        forbidden_paths=forbidden_paths,
        forbidden_patterns=forbidden_patterns,
        forbidden_commands=forbidden_commands,
        required_patterns=required_patterns,
        protected_paths=protected_paths,
        rule_text=rule_text,
        hook_message=hook_message,
        provider="deterministic",
    )


def entry_slug(entry: Correction) -> str:
    raw = entry.id
    if raw:
        # Drop leading date stamp for file names when present.
        raw = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", raw)
    return slugify(raw or entry.title)


def _blob(entry: Correction) -> str:
    parts = [
        entry.title,
        entry.message,
        entry.rationale,
        entry.snippet,
        " ".join(entry.files),
        " ".join(entry.tags),
    ]
    return "\n".join(parts).lower()


def _hits(blob: str, needles: Iterable[str]) -> list[str]:
    found = []
    for needle in needles:
        if needle.lower() in blob:
            found.append(needle)
    return found


def _globs(entry: Correction) -> list[str]:
    globs: list[str] = []
    for path in entry.files:
        norm = normalize_path(path)
        if norm and norm not in globs:
            globs.append(norm)
            if "/" in norm:
                parent = str(Pathish(norm).parent)
                wildcard = f"{parent}/**" if parent not in {".", ""} else "**/*"
                if wildcard not in globs:
                    globs.append(wildcard)
    for match in _FILE_RE.findall(" ".join([entry.message, entry.rationale, entry.snippet])):
        norm = normalize_path(match)
        if norm and norm not in globs:
            globs.append(norm)
    return globs


def _paths(entry: Correction, blob: str, hook_path: list[str]) -> tuple[list[str], list[str]]:
    forbidden: list[str] = []
    protected: list[str] = []
    candidates = list(entry.files)
    for match in _PATH_RE.findall(" ".join([entry.message, entry.rationale, entry.title])):
        candidates.append(match)
    if hook_path or "auth" in blob:
        for default in AUTH_PATHS:
            if "auth" in blob and default not in candidates:
                candidates.append(default)
    for path in candidates:
        norm = normalize_path(path)
        if not norm:
            continue
        if "auth" in norm.split("/") or hook_path:
            if norm not in protected:
                protected.append(norm)
            if norm not in forbidden:
                forbidden.append(norm)
    if "auth" in blob and not protected:
        protected.extend(AUTH_PATHS)
        forbidden.extend(AUTH_PATHS)
    return _dedupe(forbidden), _dedupe(protected)


def _forbidden_patterns(
    entry: Correction,
    blob: str,
    hook_fallback: list[str],
    eval_hits: list[str],
    rule_hits: list[str],
) -> list[str]:
    patterns: list[str] = []
    if hook_fallback or "fallback" in blob or "dataframe" in blob:
        patterns.extend(FALLBACK_PATTERNS)
    if "duckdb" in blob:
        patterns.extend(DUCKDB_FORBIDDEN)
    snippet = entry.snippet.strip()
    if (
        snippet
        and len(snippet) < 400
        and (hook_fallback or "except" in snippet.lower() or "dataframe" in snippet.lower())
    ):
        patterns.append(re.escape(snippet.splitlines()[0][:80]))
    return _dedupe(patterns)


def _required_patterns(entry: Correction, blob: str, eval_hits: list[str], rule_hits: list[str]) -> list[str]:
    patterns: list[str] = []
    if eval_hits and ("index" in blob or "migration" in blob or "unindexed" in blob):
        patterns.extend(MIGRATION_REQUIRED)
    if "duckdb" in blob:
        patterns.extend(DUCKDB_REQUIRED)
    if "fallback" in blob or "fail the load" in blob:
        patterns.append(r"raise")
    return _dedupe(patterns)


def _commands(blob: str, hook_command: list[str]) -> list[str]:
    commands: list[str] = []
    if any("force push" in item or "push --force" in item for item in hook_command) or "force push" in blob:
        commands.append(r"git\s+push\s+.*--force")
    if "rm -rf" in blob:
        commands.append(r"rm\s+-rf")
    if "drop database" in blob:
        commands.append(r"drop\s+database")
    return _dedupe(commands)


def _rule_text(entry: Correction) -> str:
    lead = entry.message.strip().rstrip(".")
    if entry.rationale.strip():
        return f"{lead}. {entry.rationale.strip()}"
    return lead + "."


def _dedupe(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen


class Pathish:
    def __init__(self, path: str) -> None:
        self.path = path.replace("\\", "/")

    @property
    def parent(self) -> str:
        if "/" not in self.path:
            return "."
        return self.path.rsplit("/", 1)[0]
