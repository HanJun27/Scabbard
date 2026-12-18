#!/usr/bin/env python3
"""One-shot helper that initialises the DVWA database inside the compose network."""
from __future__ import annotations

import http.cookiejar
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = os.environ.get("DVWA_BASE", "http://dvwa")
TOKEN_RE = re.compile(r"name='user_token' value='([0-9a-fA-F]+)'")
JAR = http.cookiejar.CookieJar()
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(JAR))


def get_page(path: str, timeout: float = 5.0) -> str:
    with OPENER.open(BASE + path, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def post_form(path: str, data: dict[str, str], timeout: float = 15.0) -> str:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    with OPENER.open(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main() -> int:
    last_error = "unknown"
    for attempt in range(60):
        try:
            page = get_page("/setup.php")
            match = TOKEN_RE.search(page)
            if not match:
                last_error = "setup page has no user_token"
                time.sleep(2)
                continue
            post_form(
                "/setup.php",
                {"create_db": "Create / Reset Database", "user_token": match.group(1)},
            )
            print(f"[dvwa-setup] database setup submitted (attempt {attempt + 1})", flush=True)
            return 0
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            time.sleep(2)
    print(f"[dvwa-setup] failed: {last_error}", file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
