import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent


class DashboardTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.output = self.path / "report.html"
        self.sample = ROOT / "alerts.example.jsonl"

    def cli(self, *options, source=None):
        return subprocess.run(
            [sys.executable, str(ROOT / "dashboard.py"), str(source or self.sample),
             str(self.output), *options], capture_output=True, text=True, timeout=5)

    def make_source(self, *rows):
        path = self.path / "input.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        return path

    def test_sample_groups_and_ranks_by_severity(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text()
        self.assertIn("3 matching of 4 unique alerts in 2 groups", page)
        self.assertIn("Repeated records ignored: 1", page)
        self.assertLess(page.index("shop-db-01"), page.index("orders-api-01"))
        self.assertNotIn("worker-01", page)

    def test_since_is_inclusive_in_utc_and_specific_state_isolated(self):
        result = self.cli("--state", "acknowledged", "--since", "2026-12-14T13:12:00+04:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text()
        self.assertIn("1 matching of 4 unique alerts in 1 group", page)
        self.assertIn("2026-12-14T09:12:00+00:00", page)
        self.assertNotIn("alert-100", page)

    def test_minimum_applied_before_group_and_empty_valid(self):
        result = self.cli("--min-severity", "critical", "--state", "closed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No alerts match", self.output.read_text())

    def test_escapes_report_fields_and_refuses_overwrite(self):
        row = {"id": 'a&b', "observed_at": "2026-01-01T10:00:00Z",
               "asset": '<img src=x onerror=x>', "rule": '<script>alert(1)</script>',
               "severity": "high", "state": "open"}
        source = self.make_source(row)
        result = self.cli(source=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text()
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&lt;img", page)
        self.assertIn("a&amp;b", page)
        self.assertNotIn("<script>", page)
        self.assertNotIn("<img", page)
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(self.output.read_text(), page)

    def test_conflict_rejects_whole_report_with_line_number(self):
        first = json.loads(self.sample.read_text().splitlines()[0])
        source = self.make_source(first, dict(first, state="closed"))
        result = self.cli(source=source)
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 2: same ID has conflicting fields", result.stderr)
        self.assertFalse(self.output.exists())

    def test_naive_input_timestamp_rejected(self):
        first = json.loads(self.sample.read_text().splitlines()[0])
        result = self.cli(source=self.make_source(dict(first, observed_at="2026-12-14T09:10:00")))
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 1: timestamp must include a timezone", result.stderr)
        self.assertFalse(self.output.exists())
