from __future__ import annotations

import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .events import utc_now


class LabError(RuntimeError):
    pass


def _slugify(value: str) -> str:
    lowered = value.lower()
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", lowered).strip("-")
    return cleaned[:60] or "task"


def _run(cmd: list[str], cwd: Path | None, timeout: float = 900) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise LabError(f"command not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise LabError(f"command timed out: {' '.join(cmd)}") from exc


class LocalLab:
    """Manage a local docker-compose challenge environment for one task."""

    def __init__(self, task: Any, repo_root: Path | str):
        self.task = task
        self.repo_root = Path(repo_root)
        self.compose_path: Path | None = None
        if getattr(task, "lab_compose", None):
            self.compose_path = Path(task.lab_compose)
        self.project_name = f"scabbard-{_slugify(str(task.id))}"

    @property
    def enabled(self) -> bool:
        return self.compose_path is not None

    def describe(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "compose_path": str(self.compose_path) if self.compose_path else None,
            "project_name": self.project_name,
            "target_url": getattr(self.task, "target_url", None),
        }

    def up(self, *, timeout: float = 600) -> None:
        if not self.enabled:
            return
        assert self.compose_path is not None
        if not self.compose_path.exists():
            raise LabError(f"compose file not found: {self.compose_path}")
        result = _run(
            [
                "docker",
                "compose",
                "-f",
                str(self.compose_path),
                "-p",
                self.project_name,
                "up",
                "-d",
                "--remove-orphans",
            ],
            cwd=self.compose_path.parent,
            timeout=timeout,
        )
        if result.returncode != 0:
            raise LabError(
                "docker compose up failed\n"
                f"stdout:\n{result.stdout[-3000:]}\nstderr:\n{result.stderr[-3000:]}"
            )

    def wait_ready(self, *, timeout: float = 180, interval: float = 1.0) -> None:
        target = getattr(self.task, "target_url", None)
        if not target:
            return
        deadline = time.monotonic() + timeout
        last_error: str | None = None
        while time.monotonic() < deadline:
            try:
                req = urllib.request.Request(target, method="GET")
                with urllib.request.urlopen(req, timeout=3) as resp:  # noqa: S310 - task URLs are local/authorized
                    resp.read(16)
                return
            except urllib.error.HTTPError:
                # Any HTTP response means the target is listening.
                return
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                time.sleep(interval)
        raise LabError(f"target did not become ready in {timeout}s: {target} ({last_error})")

    def wait_services(self, service_names: list[str] | None, *, timeout: float = 240, interval: float = 1.0) -> None:
        """Wait for one-shot compose services (e.g. a database setup helper) to exit 0."""
        if not service_names:
            return
        if not self.enabled or self.compose_path is None:
            raise LabError("wait_services requested but this task has no lab_compose")
        remaining = list(service_names)
        deadline = time.monotonic() + timeout
        last_state: dict[str, str] = {}
        while remaining and time.monotonic() < deadline:
            for service in list(remaining):
                cid_proc = _run(
                    [
                        "docker",
                        "compose",
                        "-f",
                        str(self.compose_path),
                        "-p",
                        self.project_name,
                        "ps",
                        "-a",
                        "-q",
                        service,
                    ],
                    cwd=self.compose_path.parent,
                    timeout=30,
                )
                cid = cid_proc.stdout.strip().splitlines()[0].strip() if cid_proc.stdout.strip() else ""
                if not cid:
                    last_state[service] = "not-created"
                    continue
                inspect = _run(
                    ["docker", "inspect", "-f", "{{.State.Status}} {{.State.ExitCode}}", cid],
                    cwd=None,
                    timeout=30,
                )
                parts = inspect.stdout.strip().split()
                state = parts[0] if parts else "unknown"
                exit_code = parts[1] if len(parts) > 1 else ""
                last_state[service] = f"{state}:{exit_code}"
                if state == "exited":
                    if exit_code == "0":
                        remaining.remove(service)
                    else:
                        raise LabError(f"setup service {service} exited with code {exit_code}")
            if remaining:
                time.sleep(interval)
        if remaining:
            raise LabError(f"setup services did not finish within {timeout}s: {remaining} ({last_state})")

    def down(self) -> None:
        if not self.enabled:
            return
        assert self.compose_path is not None
        try:
            result = _run(
                [
                    "docker",
                    "compose",
                    "-f",
                    str(self.compose_path),
                    "-p",
                    self.project_name,
                    "down",
                    "-v",
                    "--remove-orphans",
                ],
                cwd=self.compose_path.parent,
                timeout=300,
            )
            if result.returncode != 0:
                raise LabError(
                    "docker compose down failed\n"
                    f"stdout:\n{result.stdout[-2000:]}\nstderr:\n{result.stderr[-2000:]}"
                )
        except LabError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LabError(f"docker compose down failed: {exc}") from exc


def describe_lab(task: Any, repo_root: Path | str) -> dict[str, Any]:
    """Debug helper that returns lab metadata without touching Docker."""
    lab = LocalLab(task, repo_root)
    meta = lab.describe()
    meta["checked_at"] = utc_now()
    return meta
