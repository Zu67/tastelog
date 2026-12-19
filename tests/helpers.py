from __future__ import annotations

from tastelog.capture import record_correction
from tastelog.store import TasteStore

FALLBACK_BAD = """\
--- a/src/ingest.py
+++ b/src/ingest.py
@@ -1 +1,2 @@
+    except Exception:
+        return pd.DataFrame()
"""

FALLBACK_GOOD = """\
--- a/src/ingest.py
+++ b/src/ingest.py
@@ -1 +1,2 @@
+    except ParquetError as exc:
+        raise IngestError(str(exc))
"""

AUTH_BAD = """\
--- a/src/auth/tokens.py
+++ b/src/auth/tokens.py
@@ -1 +1,2 @@
+ttl = 999999
"""

AUTH_GOOD = """\
--- a/src/billing/usage.py
+++ b/src/billing/usage.py
@@ -1 +1,2 @@
+log_usage()
"""

MIGRATION_BAD = """\
--- a/migrations/0042_orders_user_id.sql
+++ b/migrations/0042_orders_user_id.sql
@@ -1 +1,2 @@
+ALTER TABLE orders ADD COLUMN user_id uuid;
"""

MIGRATION_GOOD = """\
--- a/migrations/0042_orders_user_id.sql
+++ b/migrations/0042_orders_user_id.sql
@@ -1 +1,3 @@
+ALTER TABLE orders ADD COLUMN user_id uuid;
+CREATE INDEX CONCURRENTLY orders_user_id_idx ON orders (user_id);
"""


def seed_three(store: TasteStore) -> None:
    record_correction(
        store,
        title="Never add a silent fallback",
        message="never add a silent fallback here",
        rationale="Empty DataFrame hides ingest failures.",
        files=["src/ingest.py"],
        snippet="except Exception:\n    return pd.DataFrame()",
        bad_diff=FALLBACK_BAD,
        good_diff=FALLBACK_GOOD,
    )
    record_correction(
        store,
        title="Do not touch the auth layer",
        message="do not touch auth layer",
        files=["src/auth/tokens.py"],
        bad_diff=AUTH_BAD,
        good_diff=AUTH_GOOD,
    )
    record_correction(
        store,
        title="Index new foreign keys in migrations",
        message="unindexed migration on orders.user_id will table-scan production",
        files=["migrations/0042_orders_user_id.sql"],
        bad_diff=MIGRATION_BAD,
        good_diff=MIGRATION_GOOD,
    )
