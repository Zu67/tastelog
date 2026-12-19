from __future__ import annotations

from helpers import seed_three
from tastelog.compiler import compile_corrections
from tastelog.evals import render_eval_table, run_evals
from tastelog.models import EvalFixture
from tastelog.store import TasteStore


def test_eval_catches_bad_and_passes_good(store: TasteStore) -> None:
    seed_three(store)
    compile_corrections(store, apply=True)
    run = run_evals(store)
    payload = run.to_dict()
    assert payload["bad_total"] == 3
    assert payload["caught"] == 3
    assert payload["good_total"] == 3
    assert payload["good_passed"] == 3
    assert run.passed is True
    table = render_eval_table(run)
    assert "CATCH" in table
    assert "PASS" in table
    assert "MISS" not in table


def test_eval_fails_when_bad_diff_not_caught(store: TasteStore) -> None:
    store.save_eval(
        EvalFixture(
            id="noop",
            title="noop",
            bad_diff="--- a/foo.py\n+++ b/foo.py\n@@ -1 +1,2 @@\n+print('ok')\n",
            good_diff="--- a/foo.py\n+++ b/foo.py\n@@ -1 +1,2 @@\n+print('ok')\n",
            forbidden_patterns=[r"this-will-never-match-zzz"],
        )
    )
    run = run_evals(store)
    assert run.passed is False
    assert run.to_dict()["caught"] == 0
