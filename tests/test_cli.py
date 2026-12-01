import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from framesift.__main__ import EXAMPLES, write_report


def cli(*args, feed=""):
    return subprocess.run([sys.executable, "-m", "framesift", *map(str, args)], input=feed,
                          text=True, capture_output=True, cwd=EXAMPLES.parent, timeout=10)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name) / "report.json"

    def test_demo_gold_and_trace(self):
        result = cli("demo", "--report", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(self.out.read_text())
        self.assertEqual(report["proposed_segments"], json.loads((EXAMPLES / "reviewer_key.json").read_text()))
        self.assertEqual(report["explanations"], [{"offset": 5, "rate_bp": 11000}])
        self.assertEqual(report["reviewer"], "fixture")
        self.assertEqual([x["after"] for x in report["history"]], [12, 2, 1, 1, 1])

    def test_human_workflow_retries_typo(self):
        result = cli("review", EXAMPLES / "pick_place.json", "--report", self.out,
                     feed="typo\ntransfer\nlift\napproach\nlift\napproach\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Unknown label", result.stderr)
        report = json.loads(self.out.read_text())
        self.assertEqual(report["reviewer"], "human")
        self.assertEqual(len(report["history"]), 5)

    def test_eof_keeps_partial_evidence(self):
        result = cli("review", EXAMPLES / "pick_place.json", "--report", self.out, feed="transfer\n")
        self.assertEqual(result.returncode, 1)
        report = json.loads(self.out.read_text())
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual(len(report["history"]), 1)
        self.assertNotIn("proposed_segments", report)

    def test_existing_report_preserved(self):
        self.out.write_text("keep")
        self.assertEqual(cli("demo", "--report", self.out).returncode, 2)
        self.assertEqual(self.out.read_text(), "keep")

    def test_parallel_report_creates_one_complete_file(self):
        def publish(i):
            try:
                write_report(self.out, {"reviewer": i})
                return i
            except FileExistsError:
                return None
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(publish, [1, 2]))
        self.assertEqual(results.count(None), 1)
        self.assertIn(json.loads(self.out.read_text())["reviewer"], results)
        self.assertEqual(list(self.out.parent.iterdir()), [self.out])

    def test_missing_invalid_and_duplicate_field_files(self):
        for data in [None, b'{"frames":', b'{"frames":2,"frames":4}', b'\xff']:
            with self.subTest(data=data):
                if data is not None:
                    self.out.write_bytes(data)
                result = cli("review", self.out)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)

    def test_no_silent_overwrite_of_input(self):
        source = (EXAMPLES / "pick_place.json").read_bytes()
        self.out.write_bytes(source)
        self.assertEqual(cli("review", self.out, "--report", self.out).returncode, 2)
        self.assertEqual(self.out.read_bytes(), source)

    def test_budget_exit_and_skip(self):
        result = cli("review", EXAMPLES / "pick_place.json", "--report", self.out,
                     "--budget", 1, feed="@skip\n")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(self.out.read_text())["status"], "budget_exhausted")

    def test_schema_errors_and_unwritable_destination(self):
        self.assertEqual(cli("demo", "--budget", "0").returncode, 2)
        self.assertEqual(cli("demo", "--report", self.out / "missing").returncode, 2)
