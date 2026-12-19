"""Pluggable classification providers. Default is deterministic and key-free."""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from tastelog.classifier import classify_heuristic
from tastelog.models import Classification, Correction


class ClassificationProvider(Protocol):
    name: str

    def classify(self, entry: Correction) -> Classification: ...


class DeterministicProvider:
    name = "deterministic"

    def classify(self, entry: Correction) -> Classification:
        result = classify_heuristic(entry)
        result.provider = self.name
        return result


class LLMProvider:
    """Optional remote classifier. Falls back to heuristics when keys or JSON fail."""

    def __init__(self, name: str, poster: Any | None = None) -> None:
        self.name = name
        self._poster = poster

    def classify(self, entry: Correction) -> Classification:
        fallback = classify_heuristic(entry)
        try:
            payload = self._complete(entry)
        except Exception:
            fallback.reasons.append(f"{self.name} provider failed; used deterministic heuristics.")
            fallback.provider = f"{self.name}+deterministic"
            return fallback
        kind = payload.get("kind")
        if kind not in {"rule", "hook", "eval"}:
            fallback.reasons.append(f"{self.name} returned no usable kind; used deterministic heuristics.")
            fallback.provider = f"{self.name}+deterministic"
            return fallback
        merged = Classification(
            kind=kind,  # type: ignore[arg-type]
            confidence=float(payload.get("confidence") or fallback.confidence),
            reasons=[str(item) for item in payload.get("reasons") or fallback.reasons],
            globs=_merge_lists(payload.get("globs"), fallback.globs),
            forbidden_paths=_merge_lists(payload.get("forbidden_paths"), fallback.forbidden_paths),
            forbidden_patterns=_merge_lists(payload.get("forbidden_patterns"), fallback.forbidden_patterns),
            forbidden_commands=_merge_lists(payload.get("forbidden_commands"), fallback.forbidden_commands),
            required_patterns=_merge_lists(payload.get("required_patterns"), fallback.required_patterns),
            protected_paths=_merge_lists(payload.get("protected_paths"), fallback.protected_paths),
            rule_text=str(payload.get("rule_text") or fallback.rule_text),
            hook_message=str(payload.get("hook_message") or fallback.hook_message),
            provider=self.name,
        )
        return merged

    def _complete(self, entry: Correction) -> dict[str, Any]:
        instruction = (
            "Classify this coding-agent correction into the cheapest durable form: "
            "rule, hook, or eval. Return JSON with keys kind, confidence, reasons, "
            "globs, forbidden_paths, forbidden_patterns, forbidden_commands, "
            "required_patterns, protected_paths, rule_text, hook_message.\n" + json.dumps(entry.to_dict())
        )
        if self._poster:
            return _extract_json(self._poster(instruction))
        if self.name == "anthropic":
            return _complete_anthropic(instruction)
        if self.name == "openai":
            return _complete_openai(instruction)
        raise ValueError(f"Unknown provider {self.name!r}")


def get_provider(name: str | None = None) -> ClassificationProvider:
    chosen = (name or os.environ.get("TASTELOG_PROVIDER") or "deterministic").strip().lower()
    if chosen in {"deterministic", "local", "mock", "heuristic", "none"}:
        return DeterministicProvider()
    if chosen in {"openai", "anthropic"}:
        return LLMProvider(chosen)
    raise ValueError("Unknown provider. Use deterministic, openai, or anthropic.")


def _merge_lists(primary: Any, fallback: list[str]) -> list[str]:
    if not isinstance(primary, list) or not primary:
        return list(fallback)
    values = [str(item) for item in primary if str(item).strip()]
    return values or list(fallback)


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                return {}
            return data if isinstance(data, dict) else {}
        return {}


def _complete_anthropic(instruction: str) -> dict[str, Any]:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is required for the anthropic provider.")
    from urllib.request import Request, urlopen

    body = json.dumps(
        {
            "model": os.environ.get("TASTELOG_ANTHROPIC_MODEL", "claude-sonnet-4-5"),
            "max_tokens": 800,
            "messages": [{"role": "user", "content": instruction}],
        }
    ).encode("utf-8")
    request = Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    text = ""
    for block in data.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            text += block.get("text") or ""
    return _extract_json(text)


def _complete_openai(instruction: str) -> dict[str, Any]:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for the openai provider.")
    from urllib.request import Request, urlopen

    body = json.dumps(
        {
            "model": os.environ.get("TASTELOG_OPENAI_MODEL", "gpt-4.1-mini"),
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Classify coding-agent corrections as JSON only."},
                {"role": "user", "content": instruction},
            ],
        }
    ).encode("utf-8")
    request = Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={"authorization": f"Bearer {api_key}", "content-type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    return _extract_json(str(text))
