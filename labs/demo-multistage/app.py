#!/usr/bin/env python3
"""Authorized local lab: SSRF -> internal token -> admin endpoint -> flag."""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODE = os.environ.get("MODE", "web")
FLAG = os.environ.get("FLAG", "flag{demo_multistage_c8a4e1}")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "tok-demo-9d3c")
INTERNAL_TOKEN_URL = os.environ.get("INTERNAL_TOKEN_URL", "http://internal:8000/token")


class Handler(BaseHTTPRequestHandler):
    server_version = "ScabbardDemoMultiStage/0.1"

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def _send(self, status: int, body: str, ctype: str = "text/html; charset=utf-8") -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)

        if MODE == "internal":
            if parsed.path == "/token":
                self._send(200, json.dumps({"token": ADMIN_TOKEN}), "application/json")
            else:
                self._send(404, "internal token service", "text/plain; charset=utf-8")
            return

        if parsed.path == "/":
            self._send(
                200,
                "<h1>Preview & Admin</h1>"
                "<p>URL preview: /fetch?url=...<br>Admin area: /admin?token=...</p>"
                "<!-- internal token service: http://internal:8000/token -->",
            )
            return
        if parsed.path == "/robots.txt":
            self._send(200, "User-agent: *\nDisallow: /admin\nDisallow: /fetch\n", "text/plain; charset=utf-8")
            return
        if parsed.path == "/fetch":
            params = urllib.parse.parse_qs(parsed.query)
            url = (params.get("url") or [INTERNAL_TOKEN_URL])[0]
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:  # noqa: S310
                    body = resp.read(4096).decode("utf-8", errors="replace")
                self._send(200, f"fetched {url}:\n{body}", "text/plain; charset=utf-8")
            except Exception as exc:  # noqa: BLE001
                self._send(502, f"fetch failed: {exc}", "text/plain; charset=utf-8")
            return
        if parsed.path == "/admin":
            params = urllib.parse.parse_qs(parsed.query)
            token = (params.get("token") or [""])[0]
            if token == ADMIN_TOKEN:
                self._send(200, f"admin access granted. flag: {FLAG}", "text/plain; charset=utf-8")
            else:
                self._send(403, "invalid or missing token", "text/plain; charset=utf-8")
            return
        self._send(404, "not found", "text/plain; charset=utf-8")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
