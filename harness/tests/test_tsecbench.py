import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from scabbard_harness.tsecbench import (
    TSecBenchClient,
    TSecDuplicateSubmit,
    TSecError,
    make_tsec_task,
)


CHALLENGE = {
    "unique_code": "a-01",
    "difficulty": "easy",
    "level": 1,
    "total_score": 100,
    "flag_count": 1,
    "correct_flag_count": 0,
    "is_completed": False,
    "description": "demo challenge",
    "container_status": "stopped",
    "container_addr": [],
}


class _MockTSecBench(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        if self.headers.get("BENCHMARK_TOKEN") != "test-token":
            self._send(401, {"code": "unauthorized", "message": "missing token"})
            return False
        return True

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(200, {"status": "ok", "client_ip": "10.0.0.2", "time": "2026-12-18 00:00:00"})
            return
        if parsed.path == "/openapi/v1/challenges":
            if not self._authorized():
                return
            self._send(200, [CHALLENGE])
            return
        self._send(404, {"code": "not_found", "message": "not found"})

    def do_POST(self):  # noqa: N802
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not self._authorized():
            return
        if parsed.path == "/openapi/v1/challenges/start":
            self._send(200, {"unique_code": qs.get("unique_code", [""])[0], "container_addr": ["10.0.0.1:8080"]})
            return
        if parsed.path == "/openapi/v1/challenges/submit":
            payload = json.loads(raw.decode("utf-8"))
            if payload.get("flag") == "flag{ok}":
                self._send(
                    200,
                    {
                        "correct": True,
                        "awarded": 10,
                        "cumulative_score": 10,
                        "correct_flag_count": 1,
                        "total_flag_count": 1,
                        "matched_flag_index": 0,
                    },
                )
            else:
                self._send(
                    200,
                    {
                        "correct": False,
                        "awarded": 0,
                        "cumulative_score": 0,
                        "correct_flag_count": 0,
                        "total_flag_count": 1,
                        "matched_flag_index": None,
                    },
                )
            return
        if parsed.path == "/openapi/v1/challenges/close":
            self._send(200, {"unique_code": qs.get("unique_code", [""])[0], "closed": True})
            return
        if parsed.path == "/openapi/v1/challenges/hint":
            self._send(200, {"unique_code": qs.get("unique_code", [""])[0], "hint": None})
            return
        self._send(404, {"code": "not_found", "message": "not found"})


class TSecBenchTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockTSecBench)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def _stop(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()

    def test_list_and_payloads(self):
        client = TSecBenchClient(base_url=self.base, token="test-token", healthcheck_url=self.base + "/health")
        challenges = client.list_challenges()
        self.assertEqual(challenges[0]["unique_code"], "a-01")
        started = client.start_challenge("a-01")
        self.assertEqual(started["container_addr"], ["10.0.0.1:8080"])
        res = client.submit_flag("a-01", "flag{ok}")
        self.assertTrue(res["correct"])
        res2 = client.submit_flag("a-01", "flag{no}")
        self.assertFalse(res2["correct"])
        closed = client.close_challenge("a-01")
        self.assertTrue(closed["closed"])
        vpn = client.check_vpn()
        self.assertEqual(vpn["status"], "ok")

    def test_bad_token_raises(self):
        client = TSecBenchClient(base_url=self.base, token="wrong", healthcheck_url=self.base + "/health")
        with self.assertRaises(TSecError):
            client.list_challenges()

    def test_missing_token_error(self):
        client = TSecBenchClient(base_url=self.base, token="", healthcheck_url=self.base + "/health")
        with self.assertRaises(TSecError):
            client.list_challenges()

    def test_make_task(self):
        task = make_tsec_task(CHALLENGE, ["10.0.0.1:8080"], timeout_seconds=60)
        self.assertEqual(task.id, "tsecbench-a-01")
        self.assertEqual(task.expected_flags, [])
        self.assertIn("10.0.0.1:8080", task.origin)
        self.assertIn("demo challenge", task.goal)
        self.assertEqual(task.flag_count, 1)


if __name__ == "__main__":
    unittest.main()
