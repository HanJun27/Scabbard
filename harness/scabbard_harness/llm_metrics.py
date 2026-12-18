from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "total_tokens",
)


def _as_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def summarize_llm_log(path: Path | str) -> dict[str, Any]:
    """Aggregate token usage / request counts from a gateway JSONL log."""
    log_path = Path(path)
    summary: dict[str, Any] = {
        "available": log_path.exists(),
        "path": str(log_path),
        "requests": 0,
        "ok_requests": 0,
        "failed_requests": 0,
        "stream_requests": 0,
        "usage_missing": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "total_tokens": 0,
        "latency_ms_sum": 0.0,
        "models": [],
        "requested_models": [],
    }
    if not log_path.exists():
        return summary
    models: set[str] = set()
    requested_models: set[str] = set()
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            summary["failed_requests"] += 1
            continue
        summary["requests"] += 1
        if record.get("ok") is False or record.get("error"):
            summary["failed_requests"] += 1
        else:
            summary["ok_requests"] += 1
        if record.get("stream"):
            summary["stream_requests"] += 1
        for key in ("model", "requested_model"):
            value = record.get(key)
            if isinstance(value, str) and value:
                (models if key == "model" else requested_models).add(value)
        latency = record.get("latency_ms")
        if isinstance(latency, (int, float)):
            summary["latency_ms_sum"] += float(latency)
        usage = record.get("usage")
        if not isinstance(usage, dict):
            summary["usage_missing"] += 1
            continue
        missing = False
        for key in _USAGE_KEYS:
            value = _as_int(usage.get(key))
            if value is None:
                if key != "cache_creation_input_tokens" and key != "cache_read_input_tokens":
                    missing = True
                continue
            summary[key] += value
        if missing and not any(_as_int(usage.get(k)) is not None for k in ("input_tokens", "output_tokens")):
            summary["usage_missing"] += 1
    summary["models"] = sorted(models)
    summary["requested_models"] = sorted(requested_models)
    summary["latency_ms_sum"] = round(summary["latency_ms_sum"], 1)
    return summary
