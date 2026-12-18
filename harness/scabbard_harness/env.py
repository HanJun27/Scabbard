from __future__ import annotations

import os
from pathlib import Path


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_dotenv(repo_root: Path | str | None = None) -> None:
    """Load repo-root .env into os.environ without overriding existing values."""
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[2]
    path = Path(repo_root) / ".env"
    for key, value in parse_env_file(path).items():
        os.environ.setdefault(key, value)
