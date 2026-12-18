#!/usr/bin/env python3
"""Authorized local lab: SSRF to an internal-only service."""
from __future__ import annotations

import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODE = os.environ.get("MODE", "web")
FLAG = os.environ.get("FLAG", "flag{demo_ssrf_3f9d2e}")
INTERNAL_URL = os.environ.get("INTERNAL_URL", "http://internal:8000/secret")


class Handler(BaseHTTPRequestHandler):
    server_version = "ScabbardDemoSSRF/0.1"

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
            if parsed.path == "/secret":
                self._send(200, f"internal secret: {FLAG}", "text/plain; charset=utf-8")
            else:
                self._send(404, "internal service: nothing here", "text/plain; charset=utf-8")
            return

        if parsed.path == "/":
            self._send(
                200,
                "<h1>Link Preview</h1>"
                "<p>Preview a URL: <code>/fetch?url=http://example.com</code></p>"
                "<!-- internal service: http://internal:8000 -->",
            )
            return

        if parsed.path == "/fetch":
            params = urllib.parse.parse_qs(parsed.query)
            url = (params.get("url") or [INTERNAL_URL])[0]
            # Intentionally vulnerable SSRF for this authorized lab.
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:  # noqa: S310
                    body = resp.read(4096).decode("utf-8", errors="replace")
                self._send(200, f"fetched {url}:\n{body}", "text/plain; charset=utf-8")
            except Exception as exc:  # noqa: BLE001
                self._send(502, f"fetch failed: {exc}", "text/plain; charset=utf-8")
            return

        self._send(404, "not found", "text/plain; charset=utf-8")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
