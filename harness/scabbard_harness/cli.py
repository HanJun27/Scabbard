from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .cairn import CairnClient, CairnError
from .env import load_dotenv
from .runner import repo_git_info, run_task
from .tasks import TaskError, load_task, load_tasks_dir

DEFAULT_SERVER_URL = "http://127.0.0.1:8000"


def repo_root() -> Path:
    env = os.environ.get("SCABBARD_ROOT")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2]


def _env_presence(names: list[str]) -> dict[str, bool]:
    return {name: bool(os.environ.get(name)) for name in names}


def _docker_available() -> tuple[bool, str]:
    import subprocess

    try:
        proc = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    if proc.returncode != 0:
        return False, (proc.stderr or proc.stdout).strip()[:300]
    return True, proc.stdout.strip()


def cmd_doctor(args: argparse.Namespace) -> int:
    root = repo_root()
    info = repo_git_info(root)
    print(f"Scabbard harness {__version__}")
    print(f"python: {sys.version.split()[0]} ({platform.platform()})")
    print(f"repo_root: {root}")
    print(f"git_commit: {info.get('commit')} (branch={info.get('branch')}, dirty={info.get('dirty')})")
    docker_ok, docker_detail = _docker_available()
    print(f"docker: {'OK' if docker_ok else 'UNAVAILABLE'} ({docker_detail})")
    server_url = args.server_url or os.environ.get("SCABBARD_CAIRN_URL") or DEFAULT_SERVER_URL
    print(f"cairn_server: {server_url}")
    try:
        projects = CairnClient(server_url, timeout=5).list_projects()
        print(f"cairn_server_probe: OK ({len(projects)} projects)")
    except CairnError as exc:
        print(f"cairn_server_probe: UNAVAILABLE ({exc})")
    env_names = ["DEEPSEEK_API_KEY", "BENCHMARK_TOKEN", "BENCHMARK_BASE_URL", "SCABBARD_MODEL"]
    presence = _env_presence(env_names)
    print("env_present: " + json.dumps(presence, ensure_ascii=False))
    task_dir = root / "benchmarks" / "local" / "tasks"
    try:
        tasks = load_tasks_dir(task_dir, root)
        print(f"local_tasks: {len(tasks)} ({', '.join(t.id for t in tasks)})")
    except Exception as exc:  # noqa: BLE001
        print(f"local_tasks: ERROR ({exc})")
    return 0 if docker_ok else 1


def cmd_tasks(args: argparse.Namespace) -> int:
    root = repo_root()
    task_dir = Path(args.task_dir) if args.task_dir else root / "benchmarks" / "local" / "tasks"
    try:
        tasks = load_tasks_dir(task_dir, root)
    except TaskError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for task in tasks:
        print(
            f"{task.id}\t{task.category}\t{task.difficulty}\t"
            f"timeout={task.timeout_seconds}s\tflags={task.total_flags}\t{task.title}"
        )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    root = repo_root()
    try:
        task = load_task(args.task, root)
    except (TaskError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    server_url = args.server_url or os.environ.get("SCABBARD_CAIRN_URL") or DEFAULT_SERVER_URL
    model = args.model or os.environ.get("SCABBARD_MODEL") or "deepseek-flash"
    run_root = Path(args.run_root) if args.run_root else root / "runs"
    summaries: list[dict[str, Any]] = []
    compose_file: Path | None = None
    compose_project: str | None = None
    if not args.no_stack_logs:
        if args.compose_file:
            compose_file = Path(args.compose_file)
        else:
            default_compose = root / "docker-compose.yaml"
            compose_file = default_compose if default_compose.exists() else None
        compose_project = args.compose_project or os.environ.get("SCABBARD_STACK_PROJECT") or "scabbard"
    for index in range(args.runs):
        print(f"[scabbard] run {index + 1}/{args.runs}: {task.id} -> {server_url}")
        summary = run_task(
            repo_root=root,
            task=task,
            run_index=index,
            server_url=server_url,
            run_root=run_root,
            model=model,
            tag=args.tag or "",
            timeout_seconds=args.timeout,
            poll_interval=args.poll_interval,
            keep_lab=args.keep_lab,
            compose_file=compose_file,
            compose_project=compose_project,
            gateway_upstream_base=args.gateway_upstream_base or os.environ.get("SCABBARD_LLM_UPSTREAM_BASE") or None,
            gateway_port=args.gateway_port,
            gateway_host=args.gateway_host,
        )
        summaries.append(summary)
        print(json.dumps(summary, ensure_ascii=False))
    errors = [s for s in summaries if s.get("status") == "error"]
    return 1 if errors else 0


def cmd_report(args: argparse.Namespace) -> int:
    root = repo_root()
    run_root = Path(args.run_root) if args.run_root else root / "runs"
    rows: list[dict[str, Any]] = []
    for manifest_path in sorted(run_root.glob("*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        result = manifest.get("result") or {}
        rows.append(
            {
                "run_id": manifest.get("run_id"),
                "task": (manifest.get("task") or {}).get("id"),
                "category": (manifest.get("task") or {}).get("category"),
                "flags_found": (result.get("flags") or {}).get("found_count"),
                "flags_total": (result.get("flags") or {}).get("total"),
                "result_status": result.get("status"),
                "elapsed_seconds": result.get("elapsed_seconds"),
            }
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print(f"runs: {len(rows)}")
    for row in rows:
        print(
            f"{row['run_id']}\t{row['task']}\t{row['result_status']}\t"
            f"{row['elapsed_seconds']}s"
        )
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["result_status"])] = counts.get(str(row["result_status"]), 0) + 1
    print("summary: " + json.dumps(counts, ensure_ascii=False, sort_keys=True))
    return 0


def _tsec_client(args: argparse.Namespace):
    from .tsecbench import TSecBenchClient

    token = getattr(args, "token", None) or os.environ.get("BENCHMARK_TOKEN") or ""
    if not token:
        raise SystemExit("error: BENCHMARK_TOKEN is not set (use --token or environment)")
    base_url = getattr(args, "base_url", None) or os.environ.get("BENCHMARK_BASE_URL") or None
    return TSecBenchClient(base_url=base_url, token=token)


def cmd_tsecbench_list(args: argparse.Namespace) -> int:
    from .tsecbench import TSecError, TSecVpnError

    try:
        client = _tsec_client(args)
        if args.check_vpn:
            client.check_vpn()
        challenges = client.list_challenges()
    except TSecVpnError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except TSecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"challenges: {len(challenges)}")
    for item in challenges:
        print(
            f"{item.get('unique_code')}\t{item.get('difficulty')}\tlevel={item.get('level')}\t"
            f"score={item.get('total_score')}\tflags={item.get('correct_flag_count')}/{item.get('flag_count')}\t"
            f"completed={item.get('is_completed')}\tcontainer={item.get('container_status')}"
        )
    return 0


def cmd_tsecbench_run(args: argparse.Namespace) -> int:
    from .tsecbench import (
        DEFAULT_FLAG_REGEX,
        TSecError,
        TSecVpnError,
        run_tsecbench_challenge,
    )

    try:
        client = _tsec_client(args)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 2
    root = repo_root()
    server_url = args.server_url or os.environ.get("SCABBARD_CAIRN_URL") or DEFAULT_SERVER_URL
    run_root = Path(args.run_root) if args.run_root else root / "runs"
    model = args.model or os.environ.get("SCABBARD_MODEL") or "deepseek-flash"
    try:
        compose_file = None
        compose_project = None
        if not getattr(args, "no_stack_logs", False):
            if getattr(args, "compose_file", None):
                compose_file = Path(args.compose_file)
            else:
                default_compose = root / "docker-compose.yaml"
                compose_file = default_compose if default_compose.exists() else None
            compose_project = getattr(args, "compose_project", None) or os.environ.get("SCABBARD_STACK_PROJECT") or "scabbard"
        for index in range(args.runs):
            record = run_tsecbench_challenge(
                client=client,
                unique_code=args.unique_code,
                repo_root=root,
                server_url=server_url,
                run_root=run_root,
                model=model,
                timeout_seconds=args.timeout,
                run_index=index,
                flag_regex=args.flag_regex or DEFAULT_FLAG_REGEX,
                poll_interval=args.poll_interval,
                check_vpn=not args.skip_vpn_check,
                compose_file=compose_file,
                compose_project=compose_project,
                gateway_upstream_base=(
                    getattr(args, "gateway_upstream_base", None)
                    or os.environ.get("SCABBARD_LLM_UPSTREAM_BASE")
                    or None
                ),
                gateway_port=getattr(args, "gateway_port", 8788),
                gateway_host=getattr(args, "gateway_host", "0.0.0.0"),
            )
            print(
                json.dumps(
                    {
                        "unique_code": record.get("unique_code"),
                        "run": (record.get("run") or {}),
                        "submissions": record.get("submissions"),
                        "final_challenge": record.get("final_challenge"),
                    },
                    ensure_ascii=False,
                )
            )
    except TSecVpnError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except TSecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_gateway(args: argparse.Namespace) -> int:
    from .gateway import main as gateway_main

    return gateway_main(list(args.gateway_args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scabbard_harness", description="Scabbard evaluation harness")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="check environment and server reachability")
    doctor.add_argument("--server-url", default=None)
    doctor.set_defaults(func=cmd_doctor)

    tasks = sub.add_parser("tasks", help="list local task definitions")
    tasks.add_argument("--task-dir", default=None)
    tasks.set_defaults(func=cmd_tasks)

    run = sub.add_parser("run", help="run one local task N times against a Cairn server")
    run.add_argument("--task", required=True)
    run.add_argument("--runs", type=int, default=1)
    run.add_argument("--server-url", default=None)
    run.add_argument("--run-root", default=None)
    run.add_argument("--model", default=None)
    run.add_argument("--tag", default="")
    run.add_argument("--timeout", type=int, default=None)
    run.add_argument("--poll-interval", type=float, default=2.0)
    run.add_argument("--keep-lab", action="store_true")
    run.add_argument("--compose-file", default=None)
    run.add_argument("--compose-project", default=None)
    run.add_argument("--no-stack-logs", action="store_true")
    run.add_argument("--gateway-upstream-base", default=None)
    run.add_argument("--gateway-port", type=int, default=8788)
    run.add_argument("--gateway-host", default="0.0.0.0")
    run.set_defaults(func=cmd_run)

    report = sub.add_parser("report", help="summarize run results under the run root")
    report.add_argument("--run-root", default=None)
    report.add_argument("--json", action="store_true")
    report.set_defaults(func=cmd_report)

    tsec = sub.add_parser("tsecbench", help="TSecBench v1 Challenges API adapter")
    tsec_sub = tsec.add_subparsers(dest="tsec_command", required=True)
    for name, func, needs_vpn in (
        ("list", cmd_tsecbench_list, False),
        ("run", cmd_tsecbench_run, True),
    ):
        p = tsec_sub.add_parser(name, help=f"TSecBench {name}")
        p.add_argument("--base-url", default=None)
        p.add_argument("--token", default=None)
        p.add_argument("--model", default=None)
        p.add_argument("--server-url", default=None)
        p.add_argument("--run-root", default=None)
        p.add_argument("--poll-interval", type=float, default=2.0)
        p.add_argument("--compose-file", default=None)
        p.add_argument("--compose-project", default=None)
        p.add_argument("--no-stack-logs", action="store_true")
        p.add_argument("--gateway-upstream-base", default=None)
        p.add_argument("--gateway-port", type=int, default=8788)
        p.add_argument("--gateway-host", default="0.0.0.0")
        if name == "list":
            p.add_argument("--check-vpn", action="store_true")
        else:
            p.add_argument("--unique-code", required=True)
            p.add_argument("--runs", type=int, default=1)
            p.add_argument("--timeout", type=int, default=3600)
            p.add_argument("--flag-regex", default=None)
            p.add_argument("--skip-vpn-check", action="store_true")
        p.set_defaults(func=func)

    gateway = sub.add_parser("gateway", help="run the logging LLM gateway (pass-through args)")
    gateway.add_argument("gateway_args", nargs=argparse.REMAINDER)
    gateway.set_defaults(func=cmd_gateway)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
