"""Guard against overcounting inherited cases and awarding credit on a skip."""

from pathlib import Path
import tempfile
import unittest

import replay_skips as probe
import review_dashboard


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.open = {"method": "suite.Base.test", "upstream": "django", "status": "pending",
                     "blood_file": "f.blood", "line": "1", "django_sqlite": "skipped",
                     "django_postgres": "skipped"}
        self.runtime = [{"defining_method": self.open["method"], "runtime_name": name,
                         "python": "skipped"} for name in ("app.A.test", "app.B.test")]
        self.base = [{"method": self.open["method"], "upstream": "django", "runtime_name": r["runtime_name"],
                      "replay": "skipped", "reason": "requires dependency"} for r in self.runtime]
        self.extra = [dict(self.base[0], replay="passed", reason=""), self.base[1]]

    def test_inheritance_counted_once_and_no_credit(self):
        results = probe.review(self.base, self.extra, self.runtime, [self.open])
        self.assertEqual(results, {self.open["method"]: ("passed", "requires dependency", "requires dependency")})
        with tempfile.TemporaryDirectory() as work:
            review_dashboard.render(Path(work), "1234abc", [self.open], [], [], [], results)
            html = (Path(work) / "index.html").read_text()
            self.assertIn("0 of 1 methods have named adaptations", html)
            self.assertIn("Another 1 passed", html)
            self.assertIn("The strict gate fails", html)

    def test_export_joins_overlapping_audits_without_double_counting(self):
        opening = [self.open, dict(self.open, method="pg", django_postgres="passed"),
                   dict(self.open, method="unconfirmed")]
        history = [{"method": self.open["method"], "review": review} for review in ("second", "first")]
        extra = {self.open["method"]: ("passed", "browser needed", "Selenium with Chrome")}
        with tempfile.TemporaryDirectory() as work:
            review_dashboard.export_open(Path(work), "1234abc", opening, history, extra)
            rows = review_dashboard.records(Path(work), "open-methods")
        self.assertEqual([r["reference_pass"] for r in rows], ["supplement", "original", "unconfirmed"])
        self.assertEqual(rows[0]["audits"], "first | second")
        self.assertEqual(rows[0]["supplement_details"], "Selenium with Chrome")
        self.assertTrue(rows[0]["blood"].endswith("/1234abc/framework/f.blood#L1"))
        self.assertFalse(rows[-1]["audits"])

    def test_browser_subset_must_match_remaining_skips(self):
        browser = dict(self.runtime[1], python="passed")
        updated = probe.supplement(self.extra, [browser], "Chrome", "requires dependency")
        self.assertEqual(self.extra[1]["replay"], "skipped")
        data = probe.review(self.base, updated, self.runtime, [self.open])
        self.assertEqual(data[self.open["method"]], ("passed", "requires dependency", "Chrome"))
        for bad in ([], [browser, browser], [self.runtime[1]], [dict(browser, defining_method="other")],
                    [dict(browser, runtime_name="app.A.test")], [dict(browser, python="expected failure")]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                probe.supplement(self.extra, bad, "Chrome", "requires dependency")
        with self.assertRaises(ValueError):
            probe.supplement(updated, [browser], "duplicate")

    def test_only_still_skipped_methods_are_reported(self):
        self.assertEqual(probe.review(self.base, self.extra, self.runtime, []), {})
        self.assertEqual(probe.review(self.base, self.extra, self.runtime,
                                      [dict(self.open, django_postgres="passed")]), {})

    def test_cannot_drop_or_reassign_a_replay(self):
        for rows in (self.extra[:1], self.extra * 2, [self.extra[0], dict(self.extra[1], method="other")],
                     [self.extra[0], dict(self.extra[1], upstream="old")],
                     [self.extra[0], dict(self.extra[1], reason="")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                probe.review(self.base, rows, self.runtime, [self.open])

    def test_runner_requires_matching_outcomes_and_reasons(self):
        cases, _ = probe.selected([self.open], self.runtime)
        reasons = [(label, name, "skipped in setup") for label, name in cases.items()]
        self.assertEqual(len(probe.reconcile(cases, self.runtime, reasons)), 2)
        for actual, info in ((self.runtime, reasons[:1]), (self.runtime[:1], reasons),
                             (self.runtime * 2, reasons), (self.runtime, [("other", "x", "z")])):
            with self.subTest(actual=actual, reasons=info), self.assertRaises(ValueError):
                probe.reconcile(cases, actual, info)


if __name__ == "__main__":
    unittest.main()
