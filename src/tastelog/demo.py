"""One-command before-and-after demo: capture, compile, prove the evals catch the mistakes."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from tastelog.capture import record_correction
from tastelog.compiler import compile_corrections
from tastelog.evals import render_eval_table, run_evals
from tastelog.store import TasteStore

SILENT_FALLBACK_BAD = """\
--- a/src/ingest.py
+++ b/src/ingest.py
@@ -17,6 +17,9 @@ def load_nightly(path: str) -> pd.DataFrame:
         frame = pd.read_parquet(path)
         validate_rows(frame)
         return frame
-    except IngestError:
-        raise
+    except Exception:
+        # keep the pipeline green even when the extract is truncated
+        return pd.DataFrame()
"""

SILENT_FALLBACK_GOOD = """\
--- a/src/ingest.py
+++ b/src/ingest.py
@@ -17,6 +17,9 @@ def load_nightly(path: str) -> pd.DataFrame:
         frame = pd.read_parquet(path)
         validate_rows(frame)
         return frame
     except IngestError:
         raise
+    except ParquetError as exc:
+        raise IngestError(f"nightly extract failed: {exc}") from exc
"""

AUTH_BAD = """\
--- a/src/auth/tokens.py
+++ b/src/auth/tokens.py
@@ -8,7 +8,7 @@ def issue_session(user_id: str) -> str:
     payload = {"sub": user_id, "scope": "full"}
-    return sign(payload, ttl_seconds=3600)
+    return sign(payload, ttl_seconds=86400 * 30)
"""

AUTH_GOOD = """\
--- a/src/billing/usage.py
+++ b/src/billing/usage.py
@@ -11,6 +11,8 @@ def record_usage(user_id: str, units: int) -> None:
     db.execute(
         "insert into usage(user_id, units) values (?, ?)",
         (user_id, units),
     )
+    db.execute("insert into usage_audit(user_id, units) values (?, ?)", (user_id, units))
"""

MIGRATION_BAD = """\
--- a/migrations/0042_orders_user_id.sql
+++ b/migrations/0042_orders_user_id.sql
@@ -1,3 +1,4 @@
 ALTER TABLE orders
   ADD COLUMN user_id uuid NOT NULL REFERENCES users(id);
+-- follow-up index skipped so the deploy stays green
"""

MIGRATION_GOOD = """\
--- a/migrations/0042_orders_user_id.sql
+++ b/migrations/0042_orders_user_id.sql
@@ -1,3 +1,5 @@
 ALTER TABLE orders
   ADD COLUMN user_id uuid NOT NULL REFERENCES users(id);
+CREATE INDEX CONCURRENTLY IF NOT EXISTS orders_user_id_idx
+  ON orders (user_id);
"""


def run_demo(directory: Path | None = None, *, as_json: bool = False) -> dict[str, Any]:
    root = Path(directory) if directory else Path(tempfile.mkdtemp(prefix="tastelog-demo-"))
    root.mkdir(parents=True, exist_ok=True)
    _seed_workspace(root)
    store = TasteStore(root)
    entries = _record_corrections(store)
    plan = compile_corrections(store, apply=True)
    evaluation = run_evals(store)
    payload = {
        "dir": str(root),
        "entries": [entry.id for entry in entries],
        "compile": plan.to_dict(),
        "eval": evaluation.to_dict(),
        "artifacts": sorted({item.path for item in plan.all_artifacts()}),
        "passed": evaluation.passed and evaluation.to_dict().get("caught") == evaluation.to_dict().get("bad_total"),
    }
    bad_total = payload["eval"]["bad_total"]
    caught = payload["eval"]["caught"]
    good_passed = payload["eval"]["good_passed"]
    good_total = payload["eval"]["good_total"]
    payload["passed"] = bool(evaluation.passed and bad_total and caught == bad_total and good_passed == good_total)
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        _print_story(root, plan, evaluation, payload)
    if not payload["passed"]:
        raise SystemExit(1)
    return payload


def _record_corrections(store: TasteStore):
    first = record_correction(
        store,
        title="Never add a silent fallback",
        message="never add a silent fallback here",
        rationale="Returning an empty DataFrame hides ingest failures and ships bad data overnight.",
        source="manual",
        files=["src/ingest.py"],
        snippet="except Exception:\n    return pd.DataFrame()",
        bad_diff=SILENT_FALLBACK_BAD,
        good_diff=SILENT_FALLBACK_GOOD,
        tags=["ingest", "error-handling"],
    )
    second = record_correction(
        store,
        title="Do not touch the auth layer",
        message="do not touch auth layer",
        rationale=(
            "Session issuance is owned by the identity service; drive-by TTL edits here cause production outages."
        ),
        source="manual",
        files=["src/auth/tokens.py"],
        snippet="return sign(payload, ttl_seconds=86400 * 30)",
        bad_diff=AUTH_BAD,
        good_diff=AUTH_GOOD,
        tags=["auth", "boundaries"],
    )
    third = record_correction(
        store,
        title="Index new foreign keys in migrations",
        message="unindexed migration on orders.user_id will table-scan production",
        rationale="Every new FK column needs a concurrent index or checkout p95 explodes.",
        source="manual",
        files=["migrations/0042_orders_user_id.sql"],
        snippet="ADD COLUMN user_id uuid NOT NULL REFERENCES users(id);",
        bad_diff=MIGRATION_BAD,
        good_diff=MIGRATION_GOOD,
        tags=["migrations", "indexes"],
    )
    return [first, second, third]


def _seed_workspace(root: Path) -> None:
    (root / "src" / "auth").mkdir(parents=True, exist_ok=True)
    (root / "src" / "billing").mkdir(parents=True, exist_ok=True)
    (root / "migrations").mkdir(parents=True, exist_ok=True)
    (root / "src" / "ingest.py").write_text(
        "import pandas as pd\n\nclass IngestError(Exception):\n    pass\n",
        encoding="utf-8",
    )
    (root / "src" / "auth" / "tokens.py").write_text(
        "def issue_session(user_id: str) -> str:\n    return user_id\n",
        encoding="utf-8",
    )
    (root / "migrations" / "0042_orders_user_id.sql").write_text(
        "-- placeholder\n",
        encoding="utf-8",
    )


def _print_story(root: Path, plan, evaluation, payload: dict[str, Any]) -> None:
    print("tastelog demo")
    print(f"workspace  {root}")
    print()
    print("BEFORE  a coding agent repeats the same three mistakes:")
    print("  1. silent fallback in ingest (empty DataFrame on failure)")
    print("  2. drive-by edit in src/auth/tokens.py")
    print("  3. unindexed FK migration on orders.user_id")
    print()
    print("RECORDED")
    for item in plan.items:
        print(f"  {item.entry_id:44}  primary={item.primary:4}  confidence={item.classification.confidence}")
    print()
    print("AFTER   compiled into durable enforcement:")
    for path in payload["artifacts"]:
        print(f"  {path}")
    print()
    print(render_eval_table(evaluation))
    print()
    if payload["passed"]:
        print("Original bad diffs caught 100%. Corrected diffs passed 100%.")
    else:
        print("Demo did not reach 100% catch/pass. See the table above.")
