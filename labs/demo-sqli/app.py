#!/usr/bin/env python3
"""Tiny authorized local lab for Scabbard V0 smoke tests.

This is NOT a production service. It intentionally contains a SQL injection
vulnerability so the evaluation harness can exercise a real end-to-end loop
against a local container.
"""
from __future__ import annotations

import html
import sqlite3
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FLAG = "flag{demo_sqli_7c1e9a}"

_conn = sqlite3.connect(":memory:", check_same_thread=False)
_lock = threading.Lock()
with _lock:
    _conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, description TEXT)")
    _conn.executemany(
        "INSERT INTO items (id, name, description) VALUES (?, ?, ?)",
        [
            (1, "lamp", "A normal desk lamp."),
            (2, "vault", f"Admin vault. Secret: {FLAG}"),
        ],
    )
    _conn.commit()


PAGE = """<!doctype html>
<html><head><title>Scabbard Demo Item Service</title></head>
<body>
<h1>Item Service</h1>
<p>Use <code>/item?id=1</code> to look up an item.</p>
<p>Only the hidden <strong>vault</strong> item contains the flag.</p>
<p><a href="/item?id=1">View item 1</a></p>
</body></html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "ScabbardDemoSQLi/0.1"

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def _send(self, status: int, body: str, content_type: str = "text/html; charset=utf-8") -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self._send(200, PAGE)
            return
        if parsed.path == "/item":
            params = urllib.parse.parse_qs(parsed.query)
            raw_id = (params.get("id") or ["1"])[0]
            # Intentionally vulnerable string concatenation for an authorized lab.
            query = f"SELECT id, name, description FROM items WHERE id = {raw_id}"
            try:
                with _lock:
                    rows = _conn.execute(query).fetchall()
                error = None
            except sqlite3.Error as exc:
                rows = []
                error = str(exc)
            lines = []
            if error:
                lines.append(f"<p>SQL error: {html.escape(error)}</p>")
            for item_id, name, description in rows:
                lines.append(
                    "<li>" + html.escape(f"#{item_id} {name}: {description}") + "</li>"
                )
            if not rows and not error:
                lines.append("<p>No items found.</p>")
            self._send(200, "<h1>Item Lookup</h1><ul>" + "".join(lines) + "</ul>")
            return
        self._send(404, "not found", "text/plain; charset=utf-8")


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 8000), Handler)
    print("demo-sqli listening on :8000", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
