#!/usr/bin/env python3
"""Render a Scabbard dispatch template into a gitignored dispatch.yaml.

Placeholders are ${UPPER_SNAKE_CASE}; they are substituted from the process
environment plus the repo-root .env (an existing process variable wins over
.env). Missing placeholders cause a non-zero exit, so credentials can never be
silently replaced by an empty string.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

PLACEHOLDER = re.compile(r"\$\{([A-Z0-9_]+)\}")


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def render(template_path: Path, output_path: Path, env_values: dict[str, str]) -> int:
    text = template_path.read_text(encoding="utf-8")
    missing: list[str] = []
    for match in PLACEHOLDER.finditer(text):
        name = match.group(1)
        if env_values.get(name) is None:
            missing.append(name)
    if missing:
        print(f"error: missing environment variables: {', '.join(sorted(set(missing)))}", file=sys.stderr)
        return 2
    rendered = PLACEHOLDER.sub(lambda m: env_values[m.group(1)], text)
    output_path.write_text(rendered, encoding="utf-8")
    print(f"rendered {template_path} -> {output_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", required=True)
    parser.add_argument("--output", default=str(root / "dispatch.yaml"))
    parser.add_argument("--env-file", default=None)
    args = parser.parse_args(argv)
    template = Path(args.template)
    if not template.is_absolute():
        template = root / template
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output

    env_values: dict[str, str] = {}
    env_values.update(load_env_file(root / ".env"))
    if args.env_file:
        env_values.update(load_env_file(Path(args.env_file)))
    env_values.update(os.environ)
    return render(template, output, env_values)


if __name__ == "__main__":
    raise SystemExit(main())
