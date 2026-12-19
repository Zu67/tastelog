from __future__ import annotations

from helpers import seed_three
from tastelog.compiler import compile_corrections
from tastelog.evals import check_diff, read_git_diff
from tastelog.store import TasteStore


def test_check_diff_flags_protected_auth_edit(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    live = """\
--- a/src/auth/tokens.py
+++ b/src/auth/tokens.py
@@ -1,2 +1,3 @@
 def issue_session(user_id: str) -> str:
+    return sign({"sub": user_id}, ttl_seconds=1)
     return user_id
"""
    run = check_diff(store, live)
    live_results = [item for item in run.results if item.label == "live"]
    assert live_results
    assert any(item.caught for item in live_results)


def test_check_diff_allows_unrelated_readme(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    live = """\
--- a/README.md
+++ b/README.md
@@ -1,2 +1,3 @@
 # app
+hello
"""
    run = check_diff(store, live)
    live_results = [item for item in run.results if item.label == "live"]
    assert all(not item.caught for item in live_results)


def test_check_diff_catches_unindexed_migration(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    live = """\
--- a/migrations/0042_orders_user_id.sql
+++ b/migrations/0042_orders_user_id.sql
@@ -1,2 +1,3 @@
 ALTER TABLE orders
+  ADD COLUMN user_id uuid NOT NULL REFERENCES users(id);
"""
    run = check_diff(store, live)
    live_results = [item for item in run.results if item.label == "live"]
    assert any(item.caught for item in live_results)


def test_read_git_diff_from_file(tmp_path, store: TasteStore) -> None:
    diff_file = tmp_path / "patch.diff"
    diff_file.write_text("diff --git a/x b/x\n", encoding="utf-8")
    assert "diff --git" in read_git_diff(store.root, diff_file)
