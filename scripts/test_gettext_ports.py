"""GNU gettext credits require distinct source definitions and fresh paired runs."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import postgres_report as reports
from postgres_report import gettext_ports as gt
import review_dashboard


NAME = gt.MERGE
INDEX = {NAME: ("pending-related", "pending.blood", 1)}
PATH = Path("merge_tests.blood")
TEST = f'test "django {NAME}" {{ assert french.gettext("fr", "I win") == "Je gagne" }}'
LABELS = {NAME: (str(PATH), 1)}


class GettextVerification(unittest.TestCase):
    def test_only_dedicated_methods_can_be_claimed(self):
        entries, native = gt.selection(INDEX, {PATH: TEST})
        self.assertEqual(entries[NAME], ("django", str(PATH), 1))
        self.assertEqual(native, ["briar.django " + NAME])
        for kind in ("related", "pending", "django"):
            with self.assertRaises(ValueError):
                gt.selection({NAME: (kind, "file", 1)}, {PATH: TEST})
        other = "i18n.tests.TranslationTests.test_override"
        with self.assertRaises(ValueError):
            gt.selection({other: INDEX[NAME]}, {PATH: TEST.replace(NAME, other)})

    def test_duplicate_or_empty_workspace(self):
        for sources in ({}, {PATH: TEST, Path("other_tests.blood"): TEST},
                        {PATH: TEST.split("{")[0] + "{ assert true }"},
                        {Path("helpers.blood"): TEST}):
            with self.assertRaises(ValueError):
                gt.selection(INDEX, sources)

    def test_skipped_duplicate_or_misidentified_originals(self):
        ok = dict(runtime_name=NAME, defining_method=NAME, python="passed")
        gt.confirm(INDEX, [ok], [])
        for rows, reasons in (([ok, ok], []), ([], []), ([dict(ok, defining_method="other")], []),
                              ([dict(ok, python="skipped")], [(NAME, NAME, "missing msgfmt")]),
                              ([dict(ok, python="expected failure")], [])):
            with self.assertRaises(ValueError):
                gt.confirm(INDEX, rows, reasons)

    def test_each_native_run_must_include_all_regressions(self):
        sources = {PATH: TEST + '\ntest "more" { assert parser_valid() }'}
        entries, manifest = gt.selection(INDEX, sources)
        for observations in ((manifest[:1], manifest), (manifest, manifest[:1])):
            with mock.patch.object(gt.ports, "validate_report", side_effect=observations):
                with self.assertRaises(ValueError):
                    gt.verify_native(Path("."), entries, manifest)

    def test_digest_and_verdict_checked(self):
        plan = gt.selection(INDEX, {PATH: TEST})
        with tempfile.TemporaryDirectory() as work, mock.patch.object(gt, "plan", return_value=plan), \
                mock.patch.object(gt, "source_hash", return_value="digest"), \
                mock.patch.object(gt, "REPORT", Path(work) / "summary.json"):
            summary = gt.summary("digest", *plan)
            gt.REPORT.write_text(gt.json.dumps(summary))
            self.assertEqual(gt.audit(), LABELS)
            for key, wrong in (("source_sha256", "other"), ("asan_passed", 0), ("release_passed", 0),
                               ("python_passed", 0), ("methods", []), ("native_tests", [])):
                gt.REPORT.write_text(gt.json.dumps({**summary, key: wrong}))
                with self.assertRaises(ValueError):
                    gt.audit()

    def test_aggregate_requires_both_baselines_skipped_and_no_other_credit(self):
        header = "method,django_sqlite,django_postgres\n"
        row = NAME + ",skipped,skipped\n"
        self.assertEqual(reports.combine(header + row, {}, {}, LABELS)[0], header)
        for data, pg, gis in ((header, {}, {}), (header + row, LABELS, {}),
                              (header + row, {}, LABELS), (header + row * 2, {}, {}),
                              (header + NAME + ",passed,skipped\n", {}, {})):
            with self.assertRaises(ValueError):
                reports.combine(data, pg, gis, LABELS)
        source = {"source_name": NAME, "status": "unreviewed", "upstream": "django"}
        rows = list(review_dashboard.named_rows([source], {}, {}, [], [], LABELS))
        self.assertEqual(rows[0][1:4], ("gettext", "gettext/merge_tests.blood", "1"))


if __name__ == "__main__":
    unittest.main()
