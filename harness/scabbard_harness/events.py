from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    """Return an RFC3339 UTC timestamp with millisecond precision."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class EventLog:
    """Append-only JSONL event writer.

    The harness writes its own events (run lifecycle, project lifecycle,
    flag checks, ...). Dispatcher/server logs and the LLM gateway log are
    written separately and referenced from the manifest.
    """

    def __init__(self, path: Path | str, run_id: str):
        self.path = Path(path)
        self.run_id = run_id
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, event_type: str, **data: Any) -> dict[str, Any]:
        record: dict[str, Any] = {
            "ts": utc_now(),
            "run_id": self.run_id,
            "type": event_type,
            "data": data,
        }
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return record
