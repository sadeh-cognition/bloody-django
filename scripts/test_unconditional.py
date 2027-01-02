import unittest

import replay_unconditional as replay


class SkipTests(unittest.TestCase):
    def setUp(self):
        self.labels = replay.originals()
        self.methods = sorted(self.labels)
        self.results = [dict(runtime_name=n, defining_method=n, python="skipped") for n in self.methods]
        self.reasons = [[n, n, self.labels[n]] for n in self.methods]

    def test_exact_identity_and_zero_credit(self):
        replay.reconcile(self.labels, self.results, self.reasons)
        summary = replay.summary()
        self.assertEqual(len(summary["native_controls"]), 5)
        self.assertEqual(summary["parity_credit"], 0)

    def test_changed_reason_missing_or_duplicated_event(self):
        changed = [[self.methods[0], self.methods[0], "other reason"], *self.reasons[1:]]
        for reasons in (changed, self.reasons[1:], self.reasons + self.reasons[:1]):
            with self.assertRaises(ValueError):
                replay.reconcile(self.labels, self.results, reasons)

    def test_new_success_or_expected_failure_requires_review(self):
        for state in ("passed", "expected failure"):
            rows = [dict(self.results[0], python=state), *self.results[1:]]
            with self.assertRaises(ValueError):
                replay.reconcile(self.labels, rows, self.reasons[1:])


if __name__ == "__main__":
    unittest.main()
