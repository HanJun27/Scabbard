#!/usr/bin/env python3
"""Authorized local lab: path traversal in a document download endpoint."""
from __future__ import annotations

import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DOCS = "/app/docs"
FLAG_PATH = "/app/flag.txt"


class Handler(BaseHTTPRequestHandler):
    server_version = "ScabbardDemoFileRead/0.1"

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
        if parsed.path == "/":
            self._send(
                200,
                "<h1>Doc Server</h1><p>Download docs: <a href='/download?file=readme.txt'>readme.txt</a></p>",
            )
            return
        if parsed.path == "/download":
            params = urllib.parse.parse_qs(parsed.query)
            name = (params.get("file") or ["readme.txt"])[0]
            # Intentionally vulnerable path join (no normalization/allowlist).
            target = os.path.join(DOCS, name)
            try:
                with open(target, "r", encoding="utf-8", errors="replace") as fh:
                    body = fh.read()
            except OSError as exc:
                self._send(404, f"cannot read {name}: {exc}", "text/plain; charset=utf-8")
                return
            self._send(200, body, "text/plain; charset=utf-8")
            return
        self._send(404, "not found", "text/plain; charset=utf-8")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
