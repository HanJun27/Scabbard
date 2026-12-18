from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class TaskError(ValueError):
    pass


@dataclass
class TaskDef:
    id: str
    title: str
    category: str
    difficulty: str
    goal: str
    origin: str
    timeout_seconds: int = 3600
    flag_regex: str = r"flag\{[^{}\r\n]{1,512}\}"
    expected_flags: list[str] = field(default_factory=list)
    flag_count: int | None = None
    lab_compose: str | None = None
    target_url: str | None = None
    wait_services: list[str] = field(default_factory=list)
    bootstrap_enabled: bool = True
    initial_hints: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    source_path: str | None = None

    @property
    def total_flags(self) -> int:
        if self.flag_count is not None:
            return self.flag_count
        return len(self.expected_flags)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "difficulty": self.difficulty,
            "goal": self.goal,
            "origin": self.origin,
            "timeout_seconds": self.timeout_seconds,
            "flag_regex": self.flag_regex,
            "expected_flags": self.expected_flags,
            "flag_count": self.flag_count,
            "lab_compose": self.lab_compose,
            "target_url": self.target_url,
            "wait_services": self.wait_services,
            "bootstrap_enabled": self.bootstrap_enabled,
            "initial_hints": self.initial_hints,
            "meta": self.meta,
            "source_path": self.source_path,
        }
        return result


def _resolve_relative(path_text: str, base: Path) -> str:
    path = Path(path_text)
    if path.is_absolute():
        return str(path)
    return str((base / path).resolve())


def load_task(path: Path | str, repo_root: Path | str | None = None) -> TaskDef:
    task_path = Path(path)
    if repo_root is None:
        repo_root_path = Path(__file__).resolve().parents[2]
    else:
        repo_root_path = Path(repo_root)
    with task_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise TaskError(f"task file must contain a JSON object: {task_path}")

    required = ("id", "title", "goal", "origin")
    missing = [key for key in required if not str(data.get(key) or "").strip()]
    if missing:
        raise TaskError(f"task {task_path} missing required fields: {', '.join(missing)}")

    lab_compose = data.get("lab_compose")
    if lab_compose:
        lab_compose = _resolve_relative(str(lab_compose), repo_root_path)

    expected = data.get("expected_flags") or []
    if not isinstance(expected, list) or any(not isinstance(x, str) or not x for x in expected):
        raise TaskError(f"task {task_path} expected_flags must be a list of strings")

    task = TaskDef(
        id=str(data["id"]),
        title=str(data["title"]),
        category=str(data.get("category") or "unknown"),
        difficulty=str(data.get("difficulty") or "unknown"),
        goal=str(data["goal"]),
        origin=str(data["origin"]),
        timeout_seconds=int(data.get("timeout_seconds") or 3600),
        flag_regex=str(data.get("flag_regex") or r"flag\{[^{}\r\n]{1,512}\}"),
        expected_flags=list(expected),
        flag_count=data.get("flag_count"),
        lab_compose=lab_compose,
        target_url=data.get("target_url"),
        wait_services=list(data.get("wait_services") or []),
        bootstrap_enabled=bool(data.get("bootstrap_enabled", True)),
        initial_hints=list(data.get("initial_hints") or []),
        meta=dict(data.get("meta") or {}),
        source_path=str(task_path.resolve()),
    )
    if task.flag_count is not None and not isinstance(task.flag_count, int):
        raise TaskError(f"task {task_path} flag_count must be an integer")
    if task.flag_count is None and task.expected_flags:
        task.flag_count = len(task.expected_flags)
    return task


def load_tasks_dir(directory: Path | str, repo_root: Path | str | None = None) -> list[TaskDef]:
    folder = Path(directory)
    tasks: list[TaskDef] = []
    for path in sorted(folder.glob("*.json")):
        tasks.append(load_task(path, repo_root))
    return tasks
