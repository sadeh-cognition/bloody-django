"""Reconciliation must not create standalone passes from helper and diagnostic replays."""
import csv
import io
import unittest
from unittest.mock import patch

import check_dispositions as check


class DispositionChecks(unittest.TestCase):
    def test_recorded(self):
        report = check.render()
        self.assertEqual(report, check.REPORT.read_text())
        rows = list(csv.DictReader(io.StringIO(report)))
        self.assertEqual(len({r["method"] for r in rows}), 84)
        self.assertEqual(sum(int(r["negative_controls"]) for r in rows), 76)
        self.assertTrue(all(r["parity_credit"] == "0" for r in rows))

    def test_mismatch_requires_both_observed_backends(self):
        self.assertEqual(check.union_mismatch(), {check.UNION})
        measured = check.union.measured_summary
        for profile in ("xe", "free"):
            def altered(folder, name, version, failed):
                result = measured(folder, name, version, failed)
                if name == profile:
                    result["matches_observed_django_vertices"]["asan"] = False
                return result
            with self.subTest(profile=profile), patch.object(check.union, "measured_summary", altered):
                with self.assertRaisesRegex(ValueError, "Oracle union"):
                    check.union_mismatch()

    def test_missing_and_duplicate_links(self):
        read = check.read
        for label in ("runner-fixtures", "nested-runner", "helper-controls", "gis-consumer"):
            rows = read(label)
            for broken in (rows[:-1], [rows[1], *rows[1:]]):
                with self.subTest(label=label, count=len(broken)), \
                     patch.object(check, "read", lambda name: broken if name == label else read(name)):
                    with self.assertRaises(ValueError):
                        check.controls()

    def test_changed_evidence(self):
        read = check.read
        for label, field, value in (("runner-fixtures", "negative", "skipped"),
                                    ("nested-runner", "django_calls", "101"),
                                    ("helper-controls", "altered", ""),
                                    ("gis-consumer", "parity_credit", "1")):
            rows = read(label)
            rows[0][field] = value
            with self.subTest(label=label), patch.object(check, "read", lambda n: rows if n == label else read(n)):
                with self.assertRaises(ValueError):
                    check.controls()


if __name__ == "__main__":
    unittest.main()
