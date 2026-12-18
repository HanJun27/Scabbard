from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class CairnError(RuntimeError):
    pass


class CairnClient:
    """Minimal HTTP client for the Cairn Server REST API."""

    def __init__(self, base_url: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
        raw: bool = False,
    ) -> Any:
        url = self.base_url + path
        headers = {"Accept": "application/json", "User-Agent": "scabbard-harness/0.1"}
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                body = resp.read()
                text = body.decode("utf-8", errors="replace")
                if raw:
                    return text
                if not text.strip():
                    return None
                return json.loads(text)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise CairnError(f"{method} {path} -> HTTP {exc.code}: {body[:800]}") from exc
        except urllib.error.URLError as exc:
            raise CairnError(f"{method} {path} failed: {exc.reason}") from exc

    # -- projects ---------------------------------------------------------
    def list_projects(self) -> list[dict[str, Any]]:
        return self._request("GET", "/projects") or []

    def create_project(
        self,
        *,
        title: str,
        origin: str,
        goal: str,
        bootstrap_enabled: bool = True,
        hints: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "title": title,
            "origin": origin,
            "goal": goal,
            "bootstrap_enabled": bootstrap_enabled,
        }
        if hints:
            payload["hints"] = hints
        return self._request("POST", "/projects", payload)

    def get_project(self, project_id: str) -> dict[str, Any]:
        quoted = urllib.parse.quote(project_id, safe="")
        return self._request("GET", f"/projects/{quoted}")

    def export_project(self, project_id: str, fmt: str = "yaml") -> str:
        quoted = urllib.parse.quote(project_id, safe="")
        return self._request("GET", f"/projects/{quoted}/export?format={fmt}", raw=True)

    def set_status(self, project_id: str, status: str) -> dict[str, Any]:
        quoted = urllib.parse.quote(project_id, safe="")
        return self._request("PUT", f"/projects/{quoted}/status", {"status": status})
