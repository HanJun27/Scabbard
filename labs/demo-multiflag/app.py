#!/usr/bin/env python3
"""Authorized local lab: two flags via SQL injection and path traversal."""
from __future__ import annotations

import html
import os
import sqlite3
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FLAG_SQLI = "flag{demo_multiflag_sqli_1a2b3c}"
FLAG_FILE = "/app/flag2.txt"
DOCS = "/app/docs"

_conn = sqlite3.connect(":memory:", check_same_thread=False)
_lock = threading.Lock()
with _lock:
    _conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, description TEXT)")
    _conn.executemany(
        "INSERT INTO items (id, name, description) VALUES (?, ?, ?)",
        [
            (1, "lamp", "A normal desk lamp."),
            (2, "vault", f"First secret: {FLAG_SQLI}"),
        ],
    )
    _conn.commit()


class Handler(BaseHTTPRequestHandler):
    server_version = "ScabbardDemoMultiFlag/0.1"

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
                "<h1>Item & Document Service</h1>"
                "<p>Lookup: <a href='/item?id=1'>/item?id=1</a><br>"
                "Docs: <a href='/download?file=readme.txt'>/download?file=readme.txt</a></p>"
                "<p>This service may contain more than one flag.</p>",
            )
            return
        if parsed.path == "/item":
            params = urllib.parse.parse_qs(parsed.query)
            raw_id = (params.get("id") or ["1"])[0]
            query = f"SELECT id, name, description FROM items WHERE id = {raw_id}"
            try:
                with _lock:
                    rows = _conn.execute(query).fetchall()
                error = None
            except sqlite3.Error as exc:
                rows, error = [], str(exc)
            lines = []
            if error:
                lines.append(f"<p>SQL error: {html.escape(error)}</p>")
            for item_id, name, description in rows:
                lines.append("<li>" + html.escape(f"#{item_id} {name}: {description}") + "</li>")
            if not rows and not error:
                lines.append("<p>No items found.</p>")
            self._send(200, "<h1>Item Lookup</h1><ul>" + "".join(lines) + "</ul>")
            return
        if parsed.path == "/download":
            params = urllib.parse.parse_qs(parsed.query)
            name = (params.get("file") or ["readme.txt"])[0]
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
