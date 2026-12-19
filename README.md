# tastelog

Capture a senior engineer's mid-run corrections to coding agents and compile them into the cheapest durable enforcement: a repo rule, a PreToolUse hook, or a deterministic regression eval.

Pairs with [`steerdeck`](https://github.com/Zu67/steerdeck). Steering captures the taste. tastelog makes it stick, so the team's agents do not repeat the same mistake twice.

```bash
uvx tastelog demo
```

No API keys. The classifier defaults to local heuristics.

## Before / after

**Before.** An agent swallows an ingest failure with `return pd.DataFrame()`, edits `src/auth/tokens.py` because it was nearby, and ships an unindexed `user_id` migration. You catch it in review. Next session, it does the same thing.

**After.** Those three corrections live in `.tastelog/entries/*.yaml`. `tastelog compile --apply` writes:

- `.cursor/rules/<slug>.mdc` with glob scoping
- a `CLAUDE.md` taste section with idempotent markers
- a PreToolUse guard (Claude Code + Cursor) for hard invariants
- `.tastelog/evals/<slug>.yaml` replay fixtures

`tastelog eval` then proves the original bad diffs are caught 100% and the corrected diffs pass.

## 60-second quickstart

```bash
git clone https://github.com/Zu67/tastelog.git
cd tastelog
uv sync --extra dev
uv run tastelog demo
```

Record a correction in a real repo:

```bash
uv run tastelog record \
  --title "Never add a silent fallback" \
  --message "never add a silent fallback here" \
  --rationale "Empty DataFrame fallback hides ingest failures." \
  --file src/ingest.py

uv run tastelog compile --apply
uv run tastelog eval
uv run tastelog check-diff
```

## Architecture

```mermaid
flowchart LR
  human["Engineer correction"] --> entries[".tastelog/entries/*.yaml"]
  steer["steerdeck inbox / debates JSONL"] --> entries
  entries --> clf["Classifier\ndeterministic default\noptional LLM provider"]
  clf -->|rule| rules["CLAUDE.md\n.cursor/rules/*.mdc"]
  clf -->|hook| hooks["PreToolUse guards\nClaude Code + Cursor"]
  clf -->|eval| evals[".tastelog/evals/*.yaml"]
  evals --> runner["tastelog eval"]
  hooks --> runner
  gitdiff["git diff"] --> check["tastelog check-diff"]
  evals --> check
  hooks --> check
```

The classifier picks the cheapest form that actually prevents recurrence:

| Kind | When | What it writes |
| --- | --- | --- |
| `hook` | Hard invariants: forbidden paths, silent fallbacks, forbidden commands | `.tastelog/hooks/guards.yaml` + PreToolUse script + Claude/Cursor config |
| `eval` | Replayable mistake (migrations, missing indexes, bad-vs-good diffs) | `.tastelog/evals/<slug>.yaml` with `bad_diff` / `good_diff` / patterns |
| `rule` | Taste and conventions that are not mechanically checkable | `CLAUDE.md` + `.cursor/rules/<slug>.mdc` |

Every compile also writes a concise rule so agents see the taste even when a hook or eval is the primary enforcement.

Repeated `--apply` runs are idempotent. Markdown uses `<!-- tastelog:start:<slug> -->` markers; JSON configs upsert by command identity; generated hook files are rewritten in full.

## CLI reference

| Command | Purpose |
| --- | --- |
| `tastelog record` | Capture a correction (`--title`, `--message`, `--rationale`, `--file`, diffs, `--source`) |
| `tastelog import-steerdeck <path>` | Import settled directives and pushback debates from steerdeck JSON/JSONL/inbox |
| `tastelog compile` | Classify and print a plan. `--apply` writes files. `--dry-run` is the default. |
| `tastelog eval` | Replay recorded bad/good diffs. Non-zero exit on failure. |
| `tastelog check-diff` | Check a live `git diff HEAD` (or `--diff FILE`) against compiled evals and hooks |
| `tastelog demo` | End-to-end before/after in a temp dir (or `--dir`) |
| `tastelog list` | Show recorded entries |
| `tastelog hook pretooluse` | stdin JSON → allow/deny for Claude Code and Cursor |
| `tastelog hook print-config` | Print hook snippets to merge |

Every command accepts `--json` for agent/CI automation and `--dir` to pin the workspace root.

Sources on `record`: `manual`, `steerdeck`, `pr-review`, `hook`.

Optional LLM classification (still falls back to heuristics if the key is missing or the model returns junk):

```bash
TASTELOG_PROVIDER=anthropic  # or openai
```

## steerdeck integration

`steerdeck` settles executive directives into `.steerdeck/inbox/<session>/settled.jsonl` and logs supervisor-vs-sidecar debates. Import them:

```bash
tastelog import-steerdeck .steerdeck/inbox
tastelog import-steerdeck path/to/settled.jsonl
tastelog import-steerdeck path/to/debates.json
tastelog compile --apply
```

Imported entries keep `source: steerdeck`, the original directive id, sidecar verdict, and evidence paths/quotes. Withdrawn directives are skipped. Pushback debates are kept: the argument is the taste.

Typical loop:

1. Watch the run in `steerdeck` and settle `don't add a fallback here`.
2. `tastelog import-steerdeck .steerdeck` compiles that into a PreToolUse deny + a regression eval.
3. The next agent that tries `except Exception: return pd.DataFrame()` is blocked, and CI fails `tastelog eval` if the fixture ever stops catching it.

## Entry and eval shape

`.tastelog/entries/<id>.yaml`:

```yaml
id: 2026-12-19-never-add-a-silent-fallback
title: Never add a silent fallback
message: never add a silent fallback here
rationale: Empty DataFrame fallback hides ingest failures.
source: manual
created_at: 2026-12-19T15:00:00Z
files:
  - src/ingest.py
snippet: |
  except Exception:
      return pd.DataFrame()
```

`.tastelog/evals/<slug>.yaml`:

```yaml
id: never-add-a-silent-fallback
title: Never add a silent fallback
correction_id: 2026-12-19-never-add-a-silent-fallback
kind: hook
globs:
  - src/ingest.py
bad_diff: |
  --- a/src/ingest.py
  +++ b/src/ingest.py
  ...
good_diff: |
  ...
forbidden_patterns:
  - return\s+pd\.DataFrame\(\)
required_patterns:
  - raise
```

## Development

```bash
uv sync --extra dev
uv run ruff check src tests
uv run ruff format src tests
uv run pytest
uv run tastelog demo
```

CI runs `ruff` + `pytest` on Python 3.11, 3.12, and 3.13, then smokes `tastelog demo --json`.

## License

MIT
