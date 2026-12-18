import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scabbard_harness.runner import run_task
from scabbard_harness.tasks import TaskDef


class _MockCairn(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    project = {
        "id": "proj_001",
        "title": "unit-demo-r0",
        "status": "active",
        "bootstrap_enabled": True,
        "created_at": "2026-12-18T00:00:00Z",
        "reason": None,
    }
    get_count = 0

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self._send(
            201,
            {
                "project": dict(self.project),
                "facts": [],
                "intents": [],
                "hints": [],
            },
        )

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/projects/proj_001/export"):
            body = "facts:\n  - id: f001\n    description: found flag{unit}\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/yaml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/projects/proj_001":
            type(self).get_count += 1
            if type(self).get_count >= 2:
                completed = dict(self.project)
                completed["status"] = "completed"
                self._send(
                    200,
                    {
                        "project": completed,
                        "facts": [
                            {"id": "origin", "description": "http://127.0.0.1"},
                            {"id": "goal", "description": "get flag"},
                            {"id": "f001", "description": "found flag{unit}"},
                        ],
                        "intents": [],
                        "hints": [],
                    },
                )
            else:
                self._send(200, {"project": self.project, "facts": [], "intents": [], "hints": []})
            return
        self._send(404, {"detail": "not found"})

    def do_PUT(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self._send(200, dict(self.project))


class RunnerTests(unittest.TestCase):
    def test_run_task_success(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockCairn)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def stop_server():
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()
        self.addCleanup(stop_server)

        repo_root = Path(__file__).resolve().parents[2]
        task = TaskDef(
            id="unit-demo",
            title="unit demo",
            category="web",
            difficulty="easy",
            goal="get the flag",
            origin="http://127.0.0.1",
            timeout_seconds=5,
            expected_flags=["flag{unit}"],
            flag_count=1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_task(
                repo_root=repo_root,
                task=task,
                run_index=0,
                server_url=f"http://127.0.0.1:{server.server_address[1]}",
                run_root=Path(tmp),
                model="deepseek-flash",
                poll_interval=0.05,
                timeout_seconds=5,
            )
            self.assertEqual(summary["status"], "success", summary)
            run_dir = Path(summary["run_dir"])
            for name in ("manifest.json", "events.jsonl", "project.json", "result.json", "metrics.json"):
                self.assertTrue((run_dir / name).exists(), name)
            manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["result"]["status"], "success")
            self.assertEqual(manifest["result"]["flags"]["found"], ["flag{unit}"])
            metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(metrics["flags_found"], 1)
            events = (run_dir / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn("project.created", events)
            self.assertIn("flag.validation", events)


if __name__ == "__main__":
    unittest.main()
