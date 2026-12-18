from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

DEFAULT_FLAG_PATTERN = r"flag\{[^{}\r\n]{1,512}\}"


def extract_flags(text: str, pattern: str = DEFAULT_FLAG_PATTERN) -> list[str]:
    """Extract unique flag-looking strings in order of first appearance."""
    if not text:
        return []
    flags: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(pattern, text, flags=re.IGNORECASE):
        value = match.group(0)
        if value not in seen:
            seen.add(value)
            flags.append(value)
    return flags


@dataclass
class FlagValidation:
    expected: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    found: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.expected)

    @property
    def complete(self) -> bool:
        return bool(self.expected) and not self.missing

    @property
    def partial(self) -> bool:
        return bool(self.found) and bool(self.missing)

    def to_dict(self) -> dict:
        return {
            "expected": self.expected,
            "candidates": self.candidates,
            "found": self.found,
            "missing": self.missing,
            "total": self.total,
            "found_count": len(self.found),
            "complete": self.complete,
            "partial": self.partial,
        }


def validate_flags(
    candidates: Iterable[str],
    expected: Iterable[str] | None = None,
) -> FlagValidation:
    """Validate extracted flags against the task's expected flags.

    The comparison is exact on the extracted flag string. For local tasks the
    expected flags are part of the harness-only task definition (never sent to
    the agent), so this is a deterministic check independent of the model.
    """
    candidates = list(dict.fromkeys(candidates))
    expected = list(dict.fromkeys(expected or []))
    if not expected:
        return FlagValidation(expected=[], candidates=candidates)
    found = [flag for flag in expected if flag in candidates]
    missing = [flag for flag in expected if flag not in candidates]
    return FlagValidation(
        expected=expected,
        candidates=candidates,
        found=found,
        missing=missing,
    )


def collect_texts(project: dict) -> list[str]:
    """Collect textual fields from a Cairn project detail that may carry flags."""
    texts: list[str] = []

    def add(value) -> None:
        if isinstance(value, str) and value:
            texts.append(value)

    add(project.get("description"))
    add(project.get("goal"))
    for fact in project.get("facts") or []:
        if not isinstance(fact, dict):
            continue
        # origin/goal are harness-supplied scaffolding, not agent findings.
        # Their text (including a flag-format example in the goal) must not be
        # mistaken for an extracted flag.
        if str(fact.get("id") or "") in {"origin", "goal"}:
            continue
        add(fact.get("description"))
    for hint in project.get("hints") or []:
        if isinstance(hint, dict):
            add(hint.get("content"))
    return texts
