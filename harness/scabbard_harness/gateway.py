"""Stdlib-only LLM logging gateway for Scabbard evaluation runs.

The gateway sits between an agent CLI (Claude Code / Codex / Pi) and the model
provider's Anthropic- or OpenAI-compatible endpoint. It transparently forwards
HTTP requests and records:

  - request metadata and (optionally) request JSON,
  - response metadata / SSE event stream / final JSON,
  - token usage extracted from Anthropic-style SSE events or JSON responses.

It has no third-party dependencies so it can run on Windows or WSL as-is.

Example:
    python -m scabbard_harness.gateway \
        --host 0.0.0.0 --port 8788 \
        --upstream-base https://api.deepseek.com/anthropic \
        --log-file runs/gateway/llm.jsonl \
        --run-id demo
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable
from urllib import error, request
from urllib.parse import urlsplit


@dataclass
class GatewayConfig:
    host: str = "127.0.0.1"
    port: int = 8788
    upstream_base: str = "https://api.deepseek.com/anthropic"
    log_file: str = "runs/gateway/llm.jsonl"
    run_id: str = "gateway"
    timeout: float = 900.0
    max_chars: int = 2_000_000


def utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class JsonlLogger:
    def __init__(self, path: Path, run_id: str, lock: threading.Lock | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self._lock = lock or threading.Lock()

    def write(self, record: dict[str, Any]) -> None:
        record = {"ts": utc_now(), "run_id": self.run_id, **record}
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")


def _truncate_text(text: str, limit: int) -> Any:
    if len(text) <= limit:
        return text
    return {"truncated": True, "length": len(text), "prefix": text[:limit]}


def _decode_json_or_text(raw: bytes, limit: int) -> Any:
    text = raw.decode("utf-8", errors="replace")
    if len(text) > limit:
        return _truncate_text(text, limit)
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        return text


def _sanitize_headers(headers: Iterable[tuple[str, str]]) -> dict[str, Any]:
    """Keep useful headers but never persist credentials in clear text."""
    keep: list[str] = []
    for key, value in headers:
        lowered = key.lower()
        if lowered in {"authorization", "x-api-key", "api-key", "proxy-authorization"}:
            digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
            keep.append(f"{key}=sha256:{digest}")
        elif lowered in {
            "content-type",
            "accept",
            "anthropic-version",
            "anthropic-beta",
            "user-agent",
            "content-length",
            "transfer-encoding",
            "connection",
            "host",
        }:
            keep.append(f"{key}={value}")
    return {"pairs": keep}


def _forward_headers(headers: Iterable[tuple[str, str]]) -> dict[str, str]:
    skip = {
        "host",
        "content-length",
        "connection",
        "transfer-encoding",
        "accept-encoding",
        "proxy-connection",
    }
    forwarded: dict[str, str] = {}
    for key, value in headers:
        if key.lower() in skip:
            continue
        forwarded[key] = value
    # Ensure the upstream sends uncompressed text so SSE parsing is deterministic.
    forwarded["Accept-Encoding"] = "identity"
    return forwarded


def _flatten_usage(usage: dict[str, Any]) -> dict[str, Any]:
    """Return a normalized usage dict while keeping the raw mapping."""
    if not isinstance(usage, dict):
        return {"raw": usage}
    input_tokens = usage.get("input_tokens", usage.get("prompt_tokens"))
    output_tokens = usage.get("output_tokens", usage.get("completion_tokens"))
    cache_read = usage.get("cache_read_input_tokens")
    cache_creation = usage.get("cache_creation_input_tokens")
    total = usage.get("total_tokens")
    if total is None and isinstance(input_tokens, int) and isinstance(output_tokens, int):
        # Include cache tokens in input total if the provider reports them
        # separately, matching Anthropic's accounting style.
        extra = 0
        if isinstance(cache_read, int):
            extra += cache_read
        if isinstance(cache_creation, int):
            extra += cache_creation
        total = input_tokens + output_tokens + extra
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": cache_creation,
        "total_tokens": total,
        "raw": usage,
    }


class _SSEParser:
    """Incrementally parse an Anthropic/OpenAI-ish SSE stream."""

    def __init__(self) -> None:
        self._buffer = b""
        self.events: list[Any] = []
        self.usage: dict[str, Any] = {}
        self.model: str | None = None
        self.message_id: str | None = None
        self.stop_reason: str | None = None

    def feed(self, chunk: bytes) -> None:
        self._buffer += chunk
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            self._feed_line(line)

    def finish(self) -> None:
        if self._buffer.strip():
            self._feed_line(self._buffer)
        self._buffer = b""

    def _feed_line(self, raw_line: bytes) -> None:
        line = raw_line.decode("utf-8", errors="replace").rstrip("\r")
        if not line or line.startswith(":"):
            return
        if not line.startswith("data:"):
            return
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            return
        try:
            event = json.loads(payload)
        except Exception:  # noqa: BLE001
            self.events.append({"unparsed_sse": payload[:2000]})
            return
        self.events.append(event)
        self._consume(event)

    def _consume(self, event: Any) -> None:
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "message_start":
            message = event.get("message") if isinstance(event.get("message"), dict) else {}
            if message.get("model"):
                self.model = message.get("model")
            if message.get("id"):
                self.message_id = message.get("id")
            usage = message.get("usage")
            if isinstance(usage, dict):
                self.usage.update(usage)
        elif kind == "message_delta":
            usage = event.get("usage")
            if isinstance(usage, dict):
                self.usage.update(usage)
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("stop_reason"):
                self.stop_reason = delta.get("stop_reason")
        elif kind == "error":
            err = event.get("error")
            if isinstance(err, dict):
                self.stop_reason = self.stop_reason or "error"


class _GatewayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ScabbardGateway/0.1"
    config: GatewayConfig
    logger: JsonlLogger

    # -- request helpers --------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - stdlib signature
        # Keep the terminal quiet; exchanges are persisted to JSONL.
        return

    def _read_body(self) -> bytes:
        transfer_encoding = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in transfer_encoding:
            chunks: list[bytes] = []
            while True:
                line = self.rfile.readline(65536)
                if not line:
                    break
                size_text = line.split(b";", 1)[0].strip()
                try:
                    size = int(size_text, 16)
                except ValueError:
                    break
                if size == 0:
                    # consume trailer lines until the blank line
                    while True:
                        trailer = self.rfile.readline(65536)
                        if not trailer or trailer in (b"\r\n", b"\n"):
                            break
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)  # trailing CRLF
            return b"".join(chunks)
        length = self.headers.get("Content-Length")
        if not length:
            return b""
        try:
            return self.rfile.read(int(length))
        except ValueError:
            return b""

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    # -- HTTP verbs -------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def _handle(self, method: str) -> None:
        started = time.monotonic()
        body = self._read_body() if method not in ("GET", "HEAD") else b""
        request_body_log: Any = None
        request_json: Any = None
        if body:
            request_body_log = _decode_json_or_text(body, self.config.max_chars)
            request_json = request_body_log if isinstance(request_body_log, dict) else None

        upstream_base = self.config.upstream_base.rstrip("/")
        upstream_url = upstream_base + self.path
        headers = _forward_headers(self.headers.items())

        record: dict[str, Any] = {
            "kind": "llm.exchange",
            "method": method,
            "path": self.path,
            "upstream_url": urlsplit(upstream_url).scheme + "://" + urlsplit(upstream_url).netloc + urlsplit(upstream_url).path,
            "headers": _sanitize_headers(self.headers.items()),
            "request": request_body_log,
        }
        # Capture the request model for convenient filtering.
        if isinstance(request_json, dict):
            if request_json.get("model"):
                record["requested_model"] = request_json.get("model")
            if request_json.get("stream") is not None:
                record["requested_stream"] = bool(request_json.get("stream"))

        upstream_req = request.Request(upstream_url, data=body if body else None, headers=headers, method=method)
        try:
            resp = request.urlopen(upstream_req, timeout=self.config.timeout)  # noqa: S310 - configured upstream
        except error.HTTPError as exc:
            err_body = exc.read()
            record.update(
                {
                    "ok": False,
                    "status": exc.code,
                    "error": "upstream_http_error",
                    "response_preview": _decode_json_or_text(err_body, min(self.config.max_chars, 20000)),
                    "latency_ms": round((time.monotonic() - started) * 1000, 1),
                }
            )
            self._log(record)
            self._relay_simple_error(exc.code, exc.headers, err_body)
            return
        except Exception as exc:  # noqa: BLE001
            record.update(
                {
                    "ok": False,
                    "status": 502,
                    "error": f"upstream_request_failed: {exc}",
                    "latency_ms": round((time.monotonic() - started) * 1000, 1),
                }
            )
            self._log(record)
            self._send_json(502, {"error": {"type": "gateway_upstream_error", "message": str(exc)}})
            return

        content_type = resp.headers.get("Content-Type", "") or ""
        is_stream = ("text/event-stream" in content_type.lower()) or bool(
            isinstance(request_json, dict) and request_json.get("stream")
        )
        try:
            if is_stream:
                self._relay_stream(resp, record, started)
            else:
                self._relay_buffered(resp, record, started)
        finally:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass

    def _relay_simple_error(self, status: int, headers: Any, body: bytes) -> None:
        self.send_response(status)
        if headers is not None:
            ctype = headers.get("Content-Type")
            if ctype:
                self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _relay_buffered(self, resp: Any, record: dict[str, Any], started: float) -> None:
        raw = resp.read()
        parsed = _decode_json_or_text(raw, self.config.max_chars)
        usage = None
        if isinstance(parsed, dict):
            if isinstance(parsed.get("usage"), dict):
                usage = _flatten_usage(parsed["usage"])
            record["model"] = parsed.get("model")
            record["stop_reason"] = parsed.get("stop_reason")
        record.update(
            {
                "ok": True,
                "status": getattr(resp, "status", None) or 200,
                "stream": False,
                "response": parsed,
                "usage": usage,
                "latency_ms": round((time.monotonic() - started) * 1000, 1),
            }
        )
        self._log(record)
        status = record["status"]
        self.send_response(status)
        for key, value in resp.headers.items():
            lowered = key.lower()
            if lowered in {"transfer-encoding", "content-length", "connection"}:
                continue
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:  # noqa: BLE001
            pass
        self.close_connection = True

    def _relay_stream(self, resp: Any, record: dict[str, Any], started: float) -> None:
        parser = _SSEParser()
        raw_chunks: list[bytes] = []
        raw_size = 0
        self.send_response(getattr(resp, "status", None) or 200)
        for key, value in resp.headers.items():
            lowered = key.lower()
            if lowered in {"transfer-encoding", "content-length", "connection"}:
                continue
            self.send_header(key, value)
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()

        try:
            while True:
                chunk = resp.read(4096)
                if not chunk:
                    break
                parser.feed(chunk)
                # Keep a bounded raw copy for diagnostics.
                if raw_size < self.config.max_chars:
                    keep = min(len(chunk), self.config.max_chars - raw_size)
                    raw_chunks.append(chunk[:keep])
                    raw_size += keep
                self._write_chunk(chunk)
        except Exception as exc:  # noqa: BLE001
            record["stream_error"] = f"{type(exc).__name__}: {exc}"
        finally:
            parser.finish()
            record.update(
                {
                    "ok": "stream_error" not in record,
                    "status": getattr(resp, "status", None) or 200,
                    "stream": True,
                    "model": parser.model,
                    "message_id": parser.message_id,
                    "stop_reason": parser.stop_reason,
                    "usage": _flatten_usage(parser.usage) if parser.usage else None,
                    "response": {"events": parser.events},
                    "latency_ms": round((time.monotonic() - started) * 1000, 1),
                }
            )
            if raw_chunks:
                record["response_raw_bytes"] = raw_size
            # Log before sending the terminal chunk so that a client that has
            # received the full response can immediately read the log file.
            self._log(record)
            try:
                self._write_chunk(b"")
            except Exception:  # noqa: BLE001
                pass
            self.close_connection = True

    def _write_chunk(self, data: bytes) -> None:
        if not data:
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.wfile.write(f"{len(data):X}\r\n".encode("ascii"))
            self.wfile.write(data)
            self.wfile.write(b"\r\n")
        self.wfile.flush()

    def _log(self, record: dict[str, Any]) -> None:
        try:
            self.logger.write(record)
        except Exception as exc:  # noqa: BLE001
            print(f"[scabbard-gateway] failed to write log: {exc}", file=sys.stderr)


class GatewayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def build_server(config: GatewayConfig, logger: JsonlLogger) -> GatewayServer:
    class Handler(_GatewayHandler):
        pass

    Handler.config = config
    Handler.logger = logger
    server = GatewayServer((config.host, config.port), Handler)
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scabbard logging LLM gateway")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--upstream-base", default="https://api.deepseek.com/anthropic")
    parser.add_argument("--log-file", default="runs/gateway/llm.jsonl")
    parser.add_argument("--run-id", default="gateway")
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--max-chars", type=int, default=2_000_000)
    args = parser.parse_args(argv)

    config = GatewayConfig(
        host=args.host,
        port=args.port,
        upstream_base=args.upstream_base,
        log_file=args.log_file,
        run_id=args.run_id,
        timeout=args.timeout,
        max_chars=args.max_chars,
    )
    logger = JsonlLogger(Path(config.log_file), config.run_id)
    server = build_server(config, logger)
    print(
        f"[scabbard-gateway] listening on {config.host}:{config.port} -> {config.upstream_base} ; log={config.log_file}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
