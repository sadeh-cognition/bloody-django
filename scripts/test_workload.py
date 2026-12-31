"""Regression checks for the workload report bundled with the development build."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from package import check_workload


class WorkloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = Path(__file__).resolve().parents[1] / "compatibility/reports/load.json"
        cls.load = json.loads(report.read_bytes())
        cls.digest = cls.load["binary_sha256"]

    def test_recorded_run(self):
        check_workload(self.load, self.digest)

    def test_incomplete_measurements(self):
        for path, replacement in [
            ("workers", 0), ("binary_sha256", "wrong executable"), ("clients", 0),
            ("seconds", 1), ("seconds", float("nan")), ("requested_seconds", -5),
            ("restart_and_integrity", "failed"), ("total", self.load["total"] + 1),
            ("counts.denied", 0), ("counts.static", -1), ("persisted_votes", 0),
            ("p95_ms", float("inf")), ("p99_ms", -1), ("latency_by_operation", {}),
            ("latency_by_operation.writes.p95_ms", self.load["latency_by_operation"]["writes"]["p99_ms"] + 1),
            ("resources.samples", 1), ("resources.after", {}), ("resources.max.rss_kib", 1),
            ("resources.before.threads", False), ("resources.after.open_fds", -1),
        ]:
            with self.subTest(path=path):
                data = deepcopy(self.load)
                parts = path.split(".")
                obj = data
                for part in parts[:-1]:
                    obj = obj[part]
                obj[parts[-1]] = replacement
                with self.assertRaises(SystemExit):
                    check_workload(data, self.digest)


if __name__ == "__main__":
    unittest.main()
