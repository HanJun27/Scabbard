import json
import tempfile
import unittest
from pathlib import Path

from scabbard_harness.events import EventLog
from scabbard_harness.flags import extract_flags, validate_flags
from scabbard_harness.tasks import TaskDef, load_task


class FlagTests(unittest.TestCase):
    def test_extract_flags_unique_order(self):
        text = "found flag{b} then flag{a} and again flag{b}"
        self.assertEqual(extract_flags(text), ["flag{b}", "flag{a}"])

    def test_extract_custom_pattern(self):
        text = "CTF{one} flag{two}"
        self.assertEqual(extract_flags(text, r"CTF\{[^}]+\}"), ["CTF{one}"])

    def test_validate_complete_partial_missing(self):
        v = validate_flags(["flag{a}"], ["flag{a}", "flag{b}"])
        self.assertEqual(v.found, ["flag{a}"])
        self.assertEqual(v.missing, ["flag{b}"])
        self.assertTrue(v.partial)
        self.assertFalse(v.complete)

        v2 = validate_flags(["flag{a}", "flag{b}"], ["flag{a}", "flag{b}"])
        self.assertTrue(v2.complete)
        self.assertEqual(v2.to_dict()["found_count"], 2)

    def test_validate_no_expected(self):
        v = validate_flags(["flag{x}"], [])
        self.assertEqual(v.candidates, ["flag{x}"])
        self.assertFalse(v.complete)


class EventTests(unittest.TestCase):
    def test_event_log_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            log = EventLog(path, "run-1")
            log.append("run.started", task_id="demo")
            log.append("project.created", project_id="p1")
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            rec = json.loads(lines[0])
            self.assertEqual(rec["run_id"], "run-1")
            self.assertEqual(rec["type"], "run.started")
            self.assertEqual(rec["data"]["task_id"], "demo")
            self.assertIn("ts", rec)


class TaskTests(unittest.TestCase):
    def test_load_repo_demo_task(self):
        root = Path(__file__).resolve().parents[2]
        task = load_task(root / "benchmarks" / "local" / "tasks" / "demo-sqli.json", root)
        self.assertIsInstance(task, TaskDef)
        self.assertEqual(task.id, "demo-sqli")
        self.assertEqual(task.total_flags, 1)
        self.assertTrue(Path(task.lab_compose or "").is_absolute())
        self.assertTrue(Path(task.lab_compose or "").exists())

    def test_load_requires_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps({"id": "x"}), encoding="utf-8")
            with self.assertRaises(Exception):
                load_task(path, tmp)


if __name__ == "__main__":
    unittest.main()
