"""Regression checks for the workload report bundled with the development build."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from package import check_recovery, check_workload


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
            ("resources.max.peak_rss_kib", 1), ("workers", 4.0), ("counts", None),
            ("resources", None), ("latency_by_operation", None), ("latency_by_operation.writes", []),
            ("total", float(self.load["total"])), ("persisted_votes", float(self.load["persisted_votes"])),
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


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = Path(__file__).resolve().parents[1] / "compatibility/reports/recovery.json"
        cls.recovery = json.loads(report.read_bytes())
        cls.digest = cls.recovery["binary_sha256"]

    def test_interrupted_write_may_have_committed(self):
        check_recovery(self.recovery, self.digest)
        for persisted in (2, 4, 6):
            with self.subTest(persisted=persisted):
                value = deepcopy(self.recovery)
                value["trials"][0].update(acknowledged=2, interrupted=4, persisted=persisted)
                check_recovery(value, self.digest)

    def test_invalid_trial(self):
        for trial in [
            {"acknowledged": 3, "persisted": 2, "interrupted": 3},
            {"acknowledged": 2, "persisted": 7, "interrupted": 4},
            {"acknowledged": 3, "persisted": 3, "interrupted": 4},
            {"acknowledged": 1, "persisted": 2, "interrupted": 5},
            {"acknowledged": 5, "persisted": 5, "interrupted": True},
            {"acknowledged": 2.5, "persisted": 3, "interrupted": 3.5},
            {"delay_ms": False}, {"delay_ms": 2}, {"persisted": None},
        ]:
            with self.subTest(trial=trial):
                value = deepcopy(self.recovery)
                value["trials"][0].update(trial)
                with self.assertRaises(SystemExit):
                    check_recovery(value, self.digest)

    def test_stale_or_incomplete_recovery(self):
        trials = self.recovery["trials"]
        for change in [
            {"binary_sha256": "stale"}, {"restart_readiness_and_integrity": "failed"},
            {"trials": None}, {"trials": trials[:-1]}, {"trials": [None, *trials[1:]]},
            {"trials": [*trials, trials[-1]]},
        ]:
            with self.subTest(change=change):
                with self.assertRaises(SystemExit):
                    check_recovery(self.recovery | change, self.digest)


if __name__ == "__main__":
    unittest.main()
