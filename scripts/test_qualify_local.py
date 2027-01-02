"""Verify separation of previous and candidate binaries, worker modes and transitions."""
import unittest

from qualify_local import check_operations, check_soak, check_writers
from unittest.mock import patch


class LocalResults(unittest.TestCase):
    def setUp(self):
        self.binary, self.previous = "b" * 64, "a" * 64
        self.supervisor = dict(binary_sha256=self.binary, votes=2, manager="systemd --user", restarts=1,
                               restart_readiness_and_integrity="passed", recovery_seconds=1.5)
        self.rollback = dict(candidate_sha256=self.binary, previous_sha256=self.previous,
                             trials=[dict(workers=n, acknowledged=4, persisted=4,
                                          votes_after_each_switch=[1, 2, 3, 4]) for n in (0, 4)])
        self.health = dict(binary_sha256=self.binary, trials=[])
        for workers in (0, 4):
            events = []
            for state, live, ready, event in (("ready", 200, 200, "initial"), ("not_ready", 200, 503, "alert"),
                                               ("ready", 200, 200, "recovery"), ("unreachable", None, None, "alert"),
                                               ("ready", 200, 200, "recovery")):
                events.append(dict(previous=events[-1]["state"] if events else None,
                                   state=state, live=live, ready=ready, event=event))
            self.health["trials"].append(dict(workers=workers, transitions=events))

    def verify(self):
        check_operations(self.health, self.supervisor, self.rollback, self.binary, self.previous)

    def test_writes_across_processes(self):
        report = dict(binary_sha256=self.binary, processes=2, workers_per_process=4, clients=8,
                      concurrent_votes=[176, 176], original_after_peer_exit=[179, 176],
                      restored_after_write=[179, 177], denied=10, integrity="passed", external_approval="pending")
        check_writers(report, self.binary)
        for changes in (dict(restored_after_write=[179, 176]), dict(binary_sha256=self.previous),
                        dict(processes=1), dict(denied=9), dict(external_approval="approved")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check_writers(report | changes, self.binary)

    @patch("qualify_local.package.check_workload")
    def test_sustained_load_requires_duration_and_clients(self, validate):
        scenario = dict(requested_seconds=900, clients=10)
        check_soak(scenario, self.binary)
        validate.assert_called_once_with(scenario, self.binary)
        for changes in (dict(requested_seconds=120), dict(clients=9)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check_soak(scenario | changes, self.binary)

    def test_complete(self):
        self.verify()

    def test_cross_build_results(self):
        self.health["binary_sha256"] = self.previous
        with self.assertRaises(ValueError):
            self.verify()

    def test_invalid_rollback(self):
        self.rollback["trials"][1]["votes_after_each_switch"][2] = 2
        with self.assertRaises(ValueError):
            self.verify()

    def test_repeated_mode(self):
        self.health["trials"][1]["workers"] = 0
        with self.assertRaises(ValueError):
            self.verify()

    def test_missing_transition(self):
        self.health["trials"][1]["transitions"].pop(2)
        with self.assertRaises(ValueError):
            self.verify()

    def test_failed_restart(self):
        self.supervisor["restarts"] = 0
        with self.assertRaises(ValueError):
            self.verify()


if __name__ == "__main__":
    unittest.main()
