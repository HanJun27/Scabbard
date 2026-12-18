#!/usr/bin/env python3
"""Render the Scabbard dispatch config and (re)start the local Cairn stack.

Profiles:
  mock      - mock workers, no model credentials needed
  deepseek  - claudecode worker -> host logging gateway -> DeepSeek

The dispatch config is rendered from configs/*.template.yaml into ./dispatch.yaml
(gitignored). .env at the repo root is read but existing process environment
variables win.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_dispatch import load_env_file  # noqa: E402

TEMPLATES = {
    "mock": "configs/dispatch.v0.mock.template.yaml",
    "deepseek": "configs/dispatch.v0.deepseek.template.yaml",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(TEMPLATES), default="mock")
    parser.add_argument("--no-build", action="store_true", help="skip docker compose build")
    parser.add_argument("--no-restart", action="store_true", help="do not restart the dispatcher after rendering")
    args = parser.parse_args(argv)

    # Load .env into the child-process environment without overriding existing vars.
    file_env = load_env_file(ROOT / ".env")
    for key, value in file_env.items():
        os.environ.setdefault(key, value)

    if args.profile == "deepseek":
        missing = []
        if not os.environ.get("SCABBARD_MODEL"):
            os.environ["SCABBARD_MODEL"] = "deepseek-flash"
        if not os.environ.get("SCABBARD_GATEWAY_URL"):
            os.environ["SCABBARD_GATEWAY_URL"] = "http://host.docker.internal:8788"
        if not os.environ.get("DEEPSEEK_API_KEY"):
            missing.append("DEEPSEEK_API_KEY")
        if missing:
            print(f"error: missing environment variables: {', '.join(missing)} (set them in .env)", file=sys.stderr)
            return 2

    template = ROOT / TEMPLATES[args.profile]
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "render_dispatch.py"), "--template", str(template)],
        cwd=str(ROOT),
    )
    if result.returncode != 0:
        return result.returncode

    compose = ["docker", "compose", "-p", os.environ.get("SCABBARD_STACK_PROJECT", "scabbard")]
    up_cmd = compose + ["up", "-d"]
    if not args.no_build:
        up_cmd.append("--build")
    print("[scabbard] " + " ".join(up_cmd))
    result = subprocess.run(up_cmd, cwd=str(ROOT))
    if result.returncode != 0:
        return result.returncode
    if not args.no_restart:
        subprocess.run(compose + ["restart", "cairn-dispatcher"], cwd=str(ROOT))
    subprocess.run(compose + ["ps"], cwd=str(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
