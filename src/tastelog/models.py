"""Domain models for corrections, classifications, evals, and compile plans."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Source = Literal["manual", "steerdeck", "pr-review", "hook"]
Kind = Literal["rule", "hook", "eval"]
SOURCES = ("manual", "steerdeck", "pr-review", "hook")
KINDS = ("rule", "hook", "eval")

MARKER_START = "tastelog:start:"
MARKER_END = "tastelog:end:"


def _clean(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return {key: _clean(item) for key, item in asdict(value).items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return value


@dataclass
class Correction:
    id: str
    title: str
    message: str
    rationale: str = ""
    source: Source = "manual"
    created_at: str = ""
    files: list[str] = field(default_factory=list)
    diff: str = ""
    snippet: str = ""
    bad_diff: str = ""
    good_diff: str = ""
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "id": self.id,
            "title": self.title,
            "message": self.message,
            "rationale": self.rationale,
            "source": self.source,
            "created_at": self.created_at,
        }
        if self.files:
            payload["files"] = list(self.files)
        if self.diff:
            payload["diff"] = self.diff
        if self.snippet:
            payload["snippet"] = self.snippet
        if self.bad_diff:
            payload["bad_diff"] = self.bad_diff
        if self.good_diff:
            payload["good_diff"] = self.good_diff
        if self.tags:
            payload["tags"] = list(self.tags)
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Correction:
        source = data.get("source") or "manual"
        if source not in SOURCES:
            source = "manual"
        files = data.get("files") or []
        if isinstance(files, str):
            files = [files]
        tags = data.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        return cls(
            id=str(data.get("id") or ""),
            title=str(data.get("title") or ""),
            message=str(data.get("message") or data.get("instruction") or ""),
            rationale=str(data.get("rationale") or ""),
            source=source,  # type: ignore[arg-type]
            created_at=str(data.get("created_at") or ""),
            files=[str(item) for item in files],
            diff=str(data.get("diff") or ""),
            snippet=str(data.get("snippet") or ""),
            bad_diff=str(data.get("bad_diff") or ""),
            good_diff=str(data.get("good_diff") or ""),
            tags=[str(item) for item in tags],
            metadata=metadata,
        )


@dataclass
class Classification:
    kind: Kind
    confidence: float
    reasons: list[str] = field(default_factory=list)
    globs: list[str] = field(default_factory=list)
    forbidden_paths: list[str] = field(default_factory=list)
    forbidden_patterns: list[str] = field(default_factory=list)
    forbidden_commands: list[str] = field(default_factory=list)
    required_patterns: list[str] = field(default_factory=list)
    protected_paths: list[str] = field(default_factory=list)
    rule_text: str = ""
    hook_message: str = ""
    provider: str = "deterministic"

    def to_dict(self) -> dict[str, Any]:
        return _clean(self)


@dataclass
class Artifact:
    path: str
    kind: Kind | Literal["config", "index"]
    content: str
    action: Literal["write", "merge"] = "write"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "kind": self.kind,
            "action": self.action,
            "bytes": len(self.content.encode("utf-8")),
        }


@dataclass
class CompileItem:
    entry_id: str
    slug: str
    title: str
    primary: Kind
    classification: Classification
    artifacts: list[Artifact] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "slug": self.slug,
            "title": self.title,
            "primary": self.primary,
            "classification": self.classification.to_dict(),
            "artifacts": [item.to_dict() for item in self.artifacts],
        }


@dataclass
class CompilePlan:
    provider: str
    applied: bool
    items: list[CompileItem] = field(default_factory=list)
    shared: list[Artifact] = field(default_factory=list)

    def all_artifacts(self) -> list[Artifact]:
        items: list[Artifact] = []
        for item in self.items:
            items.extend(item.artifacts)
        items.extend(self.shared)
        return items

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "applied": self.applied,
            "items": [item.to_dict() for item in self.items],
            "shared": [item.to_dict() for item in self.shared],
            "artifact_count": len(self.all_artifacts()),
        }


@dataclass
class EvalFixture:
    id: str
    title: str
    correction_id: str = ""
    kind: Kind = "eval"
    globs: list[str] = field(default_factory=list)
    bad_diff: str = ""
    good_diff: str = ""
    forbidden_patterns: list[str] = field(default_factory=list)
    required_patterns: list[str] = field(default_factory=list)
    protected_paths: list[str] = field(default_factory=list)
    forbidden_commands: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "correction_id": self.correction_id,
            "kind": self.kind,
        }
        if self.globs:
            payload["globs"] = list(self.globs)
        if self.bad_diff:
            payload["bad_diff"] = self.bad_diff
        if self.good_diff:
            payload["good_diff"] = self.good_diff
        if self.forbidden_patterns:
            payload["forbidden_patterns"] = list(self.forbidden_patterns)
        if self.required_patterns:
            payload["required_patterns"] = list(self.required_patterns)
        if self.protected_paths:
            payload["protected_paths"] = list(self.protected_paths)
        if self.forbidden_commands:
            payload["forbidden_commands"] = list(self.forbidden_commands)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvalFixture:
        kind = data.get("kind") or "eval"
        if kind not in KINDS:
            kind = "eval"
        return cls(
            id=str(data.get("id") or ""),
            title=str(data.get("title") or ""),
            correction_id=str(data.get("correction_id") or ""),
            kind=kind,  # type: ignore[arg-type]
            globs=[str(item) for item in data.get("globs") or []],
            bad_diff=str(data.get("bad_diff") or ""),
            good_diff=str(data.get("good_diff") or ""),
            forbidden_patterns=[str(item) for item in data.get("forbidden_patterns") or []],
            required_patterns=[str(item) for item in data.get("required_patterns") or []],
            protected_paths=[str(item) for item in data.get("protected_paths") or []],
            forbidden_commands=[str(item) for item in data.get("forbidden_commands") or []],
        )


@dataclass
class Violation:
    code: str
    detail: str
    path: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = {"code": self.code, "detail": self.detail}
        if self.path:
            payload["path"] = self.path
        return payload


@dataclass
class ScenarioResult:
    slug: str
    label: Literal["bad", "good", "live"]
    caught: bool
    violations: list[Violation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        if self.label == "good":
            return not self.caught
        return self.caught

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "label": self.label,
            "caught": self.caught,
            "ok": self.ok,
            "violations": [item.to_dict() for item in self.violations],
        }


@dataclass
class EvalRun:
    results: list[ScenarioResult] = field(default_factory=list)
    passed: bool = True

    def to_dict(self) -> dict[str, Any]:
        bad = [item for item in self.results if item.label == "bad"]
        good = [item for item in self.results if item.label == "good"]
        live = [item for item in self.results if item.label == "live"]
        return {
            "passed": self.passed,
            "caught": sum(1 for item in bad if item.ok),
            "bad_total": len(bad),
            "good_passed": sum(1 for item in good if item.ok),
            "good_total": len(good),
            "live_violations": sum(len(item.violations) for item in live),
            "results": [item.to_dict() for item in self.results],
        }


@dataclass
class Guard:
    slug: str
    title: str
    message: str
    forbidden_paths: list[str] = field(default_factory=list)
    forbidden_patterns: list[str] = field(default_factory=list)
    forbidden_commands: list[str] = field(default_factory=list)
    protected_paths: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "message": self.message,
            "forbidden_paths": list(self.forbidden_paths),
            "forbidden_patterns": list(self.forbidden_patterns),
            "forbidden_commands": list(self.forbidden_commands),
            "protected_paths": list(self.protected_paths),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Guard:
        return cls(
            slug=str(data.get("slug") or ""),
            title=str(data.get("title") or ""),
            message=str(data.get("message") or ""),
            forbidden_paths=[str(item) for item in data.get("forbidden_paths") or []],
            forbidden_patterns=[str(item) for item in data.get("forbidden_patterns") or []],
            forbidden_commands=[str(item) for item in data.get("forbidden_commands") or []],
            protected_paths=[str(item) for item in data.get("protected_paths") or []],
        )


@dataclass
class GuardSet:
    version: int = 1
    guards: list[Guard] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "guards": [item.to_dict() for item in self.guards]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GuardSet:
        guards = [Guard.from_dict(item) for item in data.get("guards") or [] if isinstance(item, dict)]
        return cls(version=int(data.get("version") or 1), guards=guards)
