"""Git-friendly YAML store under `.tastelog/`."""

from __future__ import annotations

from pathlib import Path

from tastelog.models import Correction, EvalFixture, GuardSet
from tastelog.textutil import dump_yaml, load_yaml, read_text, write_text


class TasteStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.home = self.root / ".tastelog"
        self.entries_dir = self.home / "entries"
        self.evals_dir = self.home / "evals"
        self.hooks_dir = self.home / "hooks"

    def ensure(self) -> None:
        self.entries_dir.mkdir(parents=True, exist_ok=True)
        self.evals_dir.mkdir(parents=True, exist_ok=True)
        self.hooks_dir.mkdir(parents=True, exist_ok=True)

    def entry_path(self, entry_id: str) -> Path:
        return self.entries_dir / f"{entry_id}.yaml"

    def eval_path(self, slug: str) -> Path:
        return self.evals_dir / f"{slug}.yaml"

    def save_entry(self, entry: Correction) -> Path:
        self.ensure()
        path = self.entry_path(entry.id)
        write_text(path, dump_yaml(entry.to_dict()))
        return path

    def load_entry(self, entry_id: str) -> Correction:
        path = self.entry_path(entry_id)
        data = load_yaml(read_text(path))
        if not isinstance(data, dict):
            raise ValueError(f"Invalid correction file: {path}")
        return Correction.from_dict(data)

    def list_entries(self) -> list[Correction]:
        if not self.entries_dir.exists():
            return []
        entries: list[Correction] = []
        for path in sorted(self.entries_dir.glob("*.yaml")):
            data = load_yaml(read_text(path))
            if isinstance(data, dict) and data.get("id"):
                entries.append(Correction.from_dict(data))
        return entries

    def existing_ids(self) -> set[str]:
        return {entry.id for entry in self.list_entries()}

    def save_eval(self, fixture: EvalFixture) -> Path:
        self.ensure()
        path = self.eval_path(fixture.id)
        write_text(path, dump_yaml(fixture.to_dict()))
        return path

    def list_evals(self) -> list[EvalFixture]:
        if not self.evals_dir.exists():
            return []
        fixtures: list[EvalFixture] = []
        for path in sorted(self.evals_dir.glob("*.yaml")):
            data = load_yaml(read_text(path))
            if isinstance(data, dict) and data.get("id"):
                fixtures.append(EvalFixture.from_dict(data))
        return fixtures

    def save_guards(self, guards: GuardSet) -> tuple[Path, Path]:
        self.ensure()
        yaml_path = self.hooks_dir / "guards.yaml"
        json_path = self.hooks_dir / "guards.json"
        write_text(yaml_path, dump_yaml(guards.to_dict()))
        import json

        json_path.write_text(json.dumps(guards.to_dict(), indent=2) + "\n", encoding="utf-8")
        return yaml_path, json_path

    def load_guards(self) -> GuardSet:
        path = self.hooks_dir / "guards.yaml"
        json_path = self.hooks_dir / "guards.json"
        if path.exists():
            data = load_yaml(read_text(path))
        elif json_path.exists():
            import json

            data = json.loads(read_text(json_path))
        else:
            return GuardSet()
        if not isinstance(data, dict):
            return GuardSet()
        return GuardSet.from_dict(data)


def find_workspace(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / ".tastelog").exists() or (candidate / ".git").exists():
            return candidate
    return current
