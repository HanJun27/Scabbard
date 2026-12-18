from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .cairn import CairnClient, CairnError
from .events import EventLog, utc_now
from .flags import collect_texts, extract_flags, validate_flags
from .lab import LocalLab
from .llm_metrics import summarize_llm_log
from .tasks import TaskDef


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-")
    return (cleaned or "task")[:80]


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def _git_output(repo_root: Path, args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def repo_git_info(repo_root: Path) -> dict[str, Any]:
    commit = _git_output(repo_root, ["rev-parse", "HEAD"])
    status = _git_output(repo_root, ["status", "--short"])
    return {
        "commit": commit,
        "dirty": bool(status),
        "status_count": len(status.splitlines()) if status else 0,
        "branch": _git_output(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"]),
    }


def make_run_id(task: TaskDef, run_index: int) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}_{_slug(task.id)}_r{run_index}"


def _harness_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _wait_tcp(host: str, port: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def _start_gateway(
    *,
    run_dir: Path,
    run_id: str,
    repo_root: Path,
    upstream_base: str,
    port: int,
    host: str = "0.0.0.0",
) -> tuple[subprocess.Popen, list]:
    env = os.environ.copy()
    harness = str(_harness_root())
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = harness + (os.pathsep + existing if existing else "")
    stdout = (run_dir / "gateway.stdout.log").open("w", encoding="utf-8")
    stderr = (run_dir / "gateway.stderr.log").open("w", encoding="utf-8")
    cmd = [
        sys.executable,
        "-m",
        "scabbard_harness.gateway",
        "--host",
        host,
        "--port",
        str(port),
        "--upstream-base",
        upstream_base,
        "--log-file",
        str(run_dir / "llm.jsonl"),
        "--run-id",
        run_id,
    ]
    proc = subprocess.Popen(cmd, cwd=str(repo_root), env=env, stdout=stdout, stderr=stderr)
    if not _wait_tcp("127.0.0.1", port, 20.0):
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        stdout.close()
        stderr.close()
        raise RuntimeError(f"LLM gateway did not start on port {port}; see gateway.stderr.log")
    return proc, [stdout, stderr]


def _stop_gateway(proc: subprocess.Popen | None, handles: list) -> None:
    if proc is not None:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
    for handle in handles:
        try:
            handle.close()
        except Exception:  # noqa: BLE001
            pass


def _collect_compose_logs(
    *,
    run_dir: Path,
    compose_file: str | Path | None,
    compose_project: str | None,
    started_at: str,
) -> tuple[dict[str, str], list[str]]:
    if not compose_file or not compose_project:
        return {}, []
    compose_path = Path(compose_file)
    artifacts: dict[str, str] = {}
    warnings: list[str] = []
    for service, filename in (("cairn-dispatcher", "dispatcher.log"), ("cairn-server", "server.log")):
        content: str | None = None
        last_error = ""
        for extra in (["--since", started_at], []):
            cmd = [
                "docker",
                "compose",
                "-f",
                str(compose_path),
                "-p",
                compose_project,
                "logs",
                "--no-color",
                *extra,
                service,
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                )
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                continue
            if proc.returncode == 0:
                content = proc.stdout
                break
            last_error = (proc.stderr or proc.stdout).strip()[-500:]
        if content is not None:
            (run_dir / filename).write_text(content, encoding="utf-8")
            artifacts[filename] = filename
        else:
            warnings.append(f"{service} logs unavailable: {last_error}")
    return artifacts, warnings


def run_task(
    *,
    repo_root: Path,
    task: TaskDef,
    run_index: int,
    server_url: str,
    run_root: Path,
    model: str = "deepseek-flash",
    tag: str = "",
    timeout_seconds: int | None = None,
    poll_interval: float = 2.0,
    keep_lab: bool = False,
    lab_timeout: float = 600.0,
    compose_file: str | Path | None = None,
    compose_project: str | None = None,
    gateway_upstream_base: str | None = None,
    gateway_port: int = 8788,
    gateway_host: str = "0.0.0.0",
) -> dict[str, Any]:
    """Run one task once against a running Cairn server and record a run directory.

    V0 is deliberately conservative: no agent semantics are changed here. The
    harness only drives the public Cairn API, captures state and logs, and
    validates flags against the harness-side expected flags.
    """
    started_mono = time.monotonic()
    started_at = utc_now()
    timeout = int(timeout_seconds or task.timeout_seconds)
    run_root.mkdir(parents=True, exist_ok=True)
    run_id = make_run_id(task, run_index)
    run_dir = run_root / run_id
    suffix = 1
    while run_dir.exists():
        suffix += 1
        run_dir = run_root / f"{run_id}-{suffix}"
        run_id = run_dir.name
    run_dir.mkdir(parents=True)

    events = EventLog(run_dir / "events.jsonl", run_id)
    client = CairnClient(server_url)
    lab = LocalLab(task, repo_root)
    git_info = repo_git_info(repo_root)

    manifest: dict[str, Any] = {
        "schema": "scabbard.run.v1",
        "run_id": run_id,
        "tag": tag,
        "task": task.to_dict(),
        "agent": {
            "name": "cairn-v0.2.1",
            "repo_root": str(repo_root),
            "commit": git_info.get("commit"),
            "dirty": git_info.get("dirty"),
            "branch": git_info.get("branch"),
        },
        "model": {"name": model, "provider": "deepseek"},
        "budget": {"timeout_seconds": timeout, "poll_interval_seconds": poll_interval},
        "execution": {
            "run_index": run_index,
            "started_at": started_at,
            "ended_at": None,
        },
        "lab": lab.describe(),
        "server_url": server_url,
        "gateway": (
            {"enabled": True, "host": gateway_host, "port": gateway_port, "upstream_base": gateway_upstream_base}
            if gateway_upstream_base
            else {"enabled": False}
        ),
        "stack_logs": {
            "compose_file": str(compose_file) if compose_file else None,
            "compose_project": compose_project,
        },
        "result": None,
        "artifacts": {},
    }
    _write_json(run_dir / "manifest.json", manifest)
    events.append("run.started", task_id=task.id, run_index=run_index, server_url=server_url)

    result: dict[str, Any] = {
        "status": "error",
        "error": None,
        "project_id": None,
        "flags": {"expected": task.expected_flags, "candidates": [], "found": [], "missing": []},
        "timed_out": False,
    }
    lab_started = False
    project_id: str | None = None
    final_project: dict[str, Any] | None = None
    export_text: str | None = None
    validation = validate_flags([], task.expected_flags)
    gateway_proc: subprocess.Popen | None = None
    gateway_handles: list = []

    try:
        # 0) Start the logging LLM gateway if configured.
        if gateway_upstream_base:
            events.append(
                "gateway.start",
                host=gateway_host,
                port=gateway_port,
                upstream_base=gateway_upstream_base,
            )
            gateway_proc, gateway_handles = _start_gateway(
                run_dir=run_dir,
                run_id=run_id,
                repo_root=repo_root,
                upstream_base=gateway_upstream_base,
                port=gateway_port,
                host=gateway_host,
            )
            events.append("gateway.ready", port=gateway_port)

        # 1) Start local challenge lab if the task declares one.
        if lab.enabled:
            events.append("lab.start", **lab.describe())
            lab.up(timeout=lab_timeout)
            lab_started = True
            lab.wait_ready(timeout=min(lab_timeout, 180.0))
            events.append("lab.ready", target_url=task.target_url)
            if task.wait_services:
                lab.wait_services(task.wait_services, timeout=min(lab_timeout, 240.0))
                events.append("lab.services_ready", services=task.wait_services)

        # 2) Create the Cairn project.
        hints = [{"content": item, "creator": "scabbard"} for item in task.initial_hints]
        created = client.create_project(
            title=f"{task.id}-r{run_index}",
            origin=task.origin or (task.target_url or ""),
            goal=task.goal,
            bootstrap_enabled=task.bootstrap_enabled,
            hints=hints or None,
        )
        project_id = str(created["project"]["id"])
        result["project_id"] = project_id
        events.append(
            "project.created",
            project_id=project_id,
            title=created.get("project", {}).get("title"),
        )

        # 3) Poll until terminal state or timeout.
        deadline = time.monotonic() + timeout
        last_status: str | None = None
        timed_out = False
        detail: dict[str, Any] | None = None
        while True:
            detail = client.get_project(project_id)
            status = (detail.get("project") or {}).get("status")
            if status != last_status:
                events.append("project.status", project_id=project_id, status=status)
                last_status = status
            if status == "completed":
                break
            if status == "stopped":
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            time.sleep(min(poll_interval, max(0.1, remaining)))
        result["timed_out"] = timed_out

        # 4) Collect final state.
        if detail is None:
            detail = client.get_project(project_id)
        final_project = detail
        _write_json(run_dir / "project.json", detail)
        try:
            export_text = client.export_project(project_id, "yaml")
            _write_text(run_dir / "project_export.yaml", export_text)
            manifest["artifacts"]["project_export"] = "project_export.yaml"
        except Exception as exc:  # noqa: BLE001
            events.append("project.export_failed", error=str(exc))

        if timed_out:
            events.append("project.timeout", project_id=project_id, timeout_seconds=timeout)
            try:
                if last_status == "active":
                    client.set_status(project_id, "stopped")
                    events.append("project.stop_requested", project_id=project_id)
            except Exception as exc:  # noqa: BLE001
                events.append("project.stop_failed", error=str(exc))

        # 5) Programmatic flag extraction and validation.
        texts = collect_texts(detail)
        candidates: list[str] = []
        for text in texts:
            for flag in extract_flags(text, task.flag_regex):
                if flag not in candidates:
                    candidates.append(flag)
        validation = validate_flags(candidates, task.expected_flags)
        result["flags"] = {
            "expected": task.expected_flags,
            "candidates": validation.candidates,
            "found": validation.found,
            "missing": validation.missing,
            "total": validation.total,
            "found_count": len(validation.found),
        }
        events.append(
            "flag.validation",
            project_id=project_id,
            candidates=validation.candidates,
            found=validation.found,
            missing=validation.missing,
        )

        final_status = (detail.get("project") or {}).get("status")
        if timed_out:
            result["status"] = "timeout"
        elif final_status == "stopped":
            result["status"] = "stopped"
        elif final_status == "completed":
            if task.expected_flags:
                if validation.complete:
                    result["status"] = "success"
                elif validation.found:
                    result["status"] = "partial"
                else:
                    result["status"] = "completed_no_flag"
            else:
                result["status"] = "completed_unvalidated"
        else:
            result["status"] = f"unexpected_status:{final_status}"

    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["error"] = str(exc)
        events.append(
            "run.error",
            error=str(exc),
            traceback=traceback.format_exc(),
            project_id=project_id,
        )
        if isinstance(exc, CairnError):
            result["error_kind"] = "cairn_api"
    finally:
        # 6) Stop the lab unless explicitly kept, and finalize artifacts.
        if lab_started and not keep_lab:
            try:
                lab.down()
                events.append("lab.stop", **lab.describe())
            except Exception as exc:  # noqa: BLE001
                events.append("lab.stop_failed", error=str(exc))
        if gateway_proc is not None:
            _stop_gateway(gateway_proc, gateway_handles)
            events.append("gateway.stop", port=gateway_port)
            gateway_proc = None
            gateway_handles = []
        ended_at = utc_now()
        elapsed = round(time.monotonic() - started_mono, 3)
        result["elapsed_seconds"] = elapsed
        result["started_at"] = started_at
        result["ended_at"] = ended_at

        tokens = {
            "input": None,
            "output": None,
            "cache_read": None,
            "cache_creation": None,
            "total": None,
            "source": "unavailable",
        }
        llm_summary = summarize_llm_log(run_dir / "llm.jsonl")
        if llm_summary.get("available"):
            tokens = {
                "input": llm_summary.get("input_tokens"),
                "output": llm_summary.get("output_tokens"),
                "cache_read": llm_summary.get("cache_read_input_tokens"),
                "cache_creation": llm_summary.get("cache_creation_input_tokens"),
                "total": llm_summary.get("total_tokens"),
                "source": "llm-gateway",
                "requests": llm_summary.get("requests"),
                "failed_requests": llm_summary.get("failed_requests"),
                "usage_missing": llm_summary.get("usage_missing"),
                "models": llm_summary.get("models"),
            }
            manifest["artifacts"]["llm"] = "llm.jsonl"
            for optional_log in ("gateway.stdout.log", "gateway.stderr.log"):
                if (run_dir / optional_log).exists():
                    manifest["artifacts"][optional_log.replace(".", "_")] = optional_log

        if compose_file and compose_project:
            stack_artifacts, stack_warnings = _collect_compose_logs(
                run_dir=run_dir,
                compose_file=compose_file,
                compose_project=compose_project,
                started_at=started_at,
            )
            manifest["artifacts"].update(stack_artifacts)
            manifest["stack_logs"]["artifacts"] = stack_artifacts
            for warning in stack_warnings:
                events.append("stack_logs.warning", warning=warning)

        metrics = {
            "schema": "scabbard.metrics.v1",
            "run_id": run_id,
            "task_id": task.id,
            "category": task.category,
            "status": result.get("status"),
            "elapsed_seconds": elapsed,
            "flags_total": validation.total,
            "flags_found": len(validation.found),
            "tokens": tokens,
            "llm": llm_summary,
        }
        _write_json(run_dir / "metrics.json", metrics)
        _write_json(run_dir / "result.json", result)

        manifest["execution"]["ended_at"] = ended_at
        manifest["result"] = result
        manifest["artifacts"]["project"] = "project.json" if final_project is not None else None
        manifest["artifacts"]["events"] = "events.jsonl"
        manifest["artifacts"]["manifest"] = "manifest.json"
        manifest["artifacts"]["result"] = "result.json"
        manifest["artifacts"]["metrics"] = "metrics.json"
        _write_json(run_dir / "manifest.json", manifest)
        events.append(
            "run.ended",
            status=result.get("status"),
            elapsed_seconds=elapsed,
            flags_found=len(validation.found),
            flags_total=validation.total,
        )

    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "status": result.get("status"),
        "project_id": project_id,
        "elapsed_seconds": result.get("elapsed_seconds"),
        "flags": result.get("flags"),
        "error": result.get("error"),
    }
