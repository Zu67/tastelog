from __future__ import annotations

from pathlib import Path

import pytest

from tastelog.store import TasteStore


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def store(workspace: Path) -> TasteStore:
    store = TasteStore(workspace)
    store.ensure()
    return store
