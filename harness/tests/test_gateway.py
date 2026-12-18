import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scabbard_harness.gateway import GatewayConfig, JsonlLogger, build_server


SSE_BODY = (
    'event: message_start\n'
    'data: {"type":"message_start","message":{"id":"msg_test","model":"deepseek-flash",'
    '"usage":{"input_tokens":12,"output_tokens":1,"cache_read_input_tokens":2,"cache_creation_input_tokens":0}}}\n\n'
    'event: content_block_start\n'
    'data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n'
    'event: content_block_delta\n'
    'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hello"}}\n\n'
    'event: message_delta\n'
    'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":5}}\n\n'
    'event: message_stop\n'
    'data: {"type":"message_stop"}\n\n'
).encode("utf-8")


class _MockUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        payload = json.loads(raw.decode("utf-8"))
        if payload.get("stream"):
            body = SSE_BODY
            ctype = "text/event-stream"
        else:
            body = json.dumps(
                {
                    "id": "msg_test",
                    "model": "deepseek-flash",
                    "stop_reason": "end_turn",
                    "content": [{"type": "text", "text": "hello"}],
                    "usage": {"input_tokens": 7, "output_tokens": 3},
                }
            ).encode("utf-8")
            ctype = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start_server(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def _stop_server(server, thread):
    server.shutdown()
    thread.join(timeout=2)
    server.server_close()


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), _MockUpstream)
        self.upstream_thread = _start_server(self.upstream)
        self.addCleanup(_stop_server, self.upstream, self.upstream_thread)

        self.log_path = Path(self.tmp.name) / "llm.jsonl"
        self.config = GatewayConfig(
            host="127.0.0.1",
            port=0,
            upstream_base=f"http://127.0.0.1:{self.upstream.server_address[1]}",
            log_file=str(self.log_path),
            run_id="test-run",
        )
        self.logger = JsonlLogger(self.log_path, "test-run")
        self.gateway = build_server(self.config, self.logger)
        self.gateway_thread = _start_server(self.gateway)
        self.addCleanup(_stop_server, self.gateway, self.gateway_thread)
        self.base = f"http://127.0.0.1:{self.gateway.server_address[1]}"

    def _post(self, payload: dict) -> bytes:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.base + "/v1/messages",
            data=data,
            headers={"Content-Type": "application/json", "Authorization": "Bearer test-key"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.read()

    def test_streaming_usage_is_logged(self):
        body = self._post({"model": "deepseek-flash", "stream": True, "messages": []})
        self.assertIn(b"message_stop", body)
        lines = self.log_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertTrue(rec["stream"])
        self.assertEqual(rec["usage"]["input_tokens"], 12)
        self.assertEqual(rec["usage"]["output_tokens"], 5)
        self.assertEqual(rec["usage"]["cache_read_input_tokens"], 2)
        self.assertEqual(rec["stop_reason"], "end_turn")
        self.assertEqual(rec["model"], "deepseek-flash")
        self.assertTrue(
            any(str(pair).lower().startswith("authorization=sha256") for pair in rec["headers"]["pairs"]),
            rec["headers"],
        )
        self.assertNotIn("test-key", json.dumps(rec, ensure_ascii=False))

    def test_non_streaming_usage_is_logged(self):
        body = self._post({"model": "deepseek-flash", "stream": False, "messages": []})
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["id"], "msg_test")
        rec = json.loads(self.log_path.read_text(encoding="utf-8").strip().splitlines()[0])
        self.assertFalse(rec["stream"])
        self.assertEqual(rec["usage"]["input_tokens"], 7)
        self.assertEqual(rec["usage"]["output_tokens"], 3)
        self.assertEqual(rec["usage"]["total_tokens"], 10)


if __name__ == "__main__":
    unittest.main()
