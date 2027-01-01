"""Verify isolated documentation coverage and inherited case reconciliation."""
import unittest

import postgres_report as reports
from postgres_report import doc_ports as docs
import review_dashboard
import repeated_bodies


NAME = "admin_docs.test_views.AdminDocViewTests.test_index"
FILE = "admin_doc_http_tests.blood"
INHERITED = "admin_docs.test_views.AdminDocViewWithMultipleEngines.test_index"
CASES = {NAME: NAME, INHERITED: NAME}
METHODS = {NAME: (FILE, 8)}
INDEX = {NAME: ("related", FILE, 8)}
ROW = dict(status="partial", native_file=FILE, line="8", release="pass", asan="pass")


class DocumentationEvidence(unittest.TestCase):
    def test_require_original_and_inherited_executions(self):
        inventory = [dict(defining_method=name, runtime_name=label, python="skipped")
                     for label, name in CASES.items()]
        self.assertEqual(docs.selected(inventory), CASES)
        successful = [dict(r, python="passed") for r in inventory]
        docs.confirm(CASES, successful, [])
        for rows in (successful[:1], successful + successful[:1], inventory,
                     [successful[0], dict(successful[1], defining_method=INHERITED)]):
            with self.assertRaises(ValueError):
                docs.confirm(CASES, rows, [])
        with self.assertRaises(ValueError):
            docs.confirm(CASES, inventory, [(n, v, "skipped") for n, v in CASES.items()])

    def test_accept_only_dedicated_paired_methods(self):
        self.assertEqual(docs.paired(CASES, INDEX, {NAME: ROW}), METHODS)
        for key in ["native_file", "status", "line", "asan", "release"]:
            with self.assertRaises(ValueError):
                docs.paired(CASES, INDEX, {NAME: dict(ROW, **{key: ""})})
        for kind in ("django", "pending-related"):
            with self.assertRaises(ValueError):
                docs.paired(CASES, {NAME: (kind, FILE, 8)}, {NAME: ROW})
        self.assertEqual(docs.paired(CASES, {NAME: ("related", "old.blood", 8)}, {}), {})
        with self.assertRaises(ValueError):
            docs.paired({}, INDEX, {NAME: ROW})

    def test_combined_and_review(self):
        header = "method,status,django_sqlite,django_postgres\n"
        row = NAME + ",partial,skipped,skipped\n"
        self.assertEqual(reports.combine(header + row, {}, docs=METHODS)[0], header)
        for original in (row.replace("partial", "ported"), row.replace("skipped", "passed"), row * 2, ""):
            with self.assertRaises(ValueError):
                reports.combine(header + original, {}, docs=METHODS)
        with self.assertRaises(ValueError):
            reports.combine(header + row, METHODS, docs=METHODS)
        source = dict(ROW, source_name=NAME, upstream="django")
        names = list(review_dashboard.named_rows([source], {}, {}, [], [], docs=METHODS))
        self.assertEqual(names[0][1:4], ("docutils", "framework/" + FILE, "8"))

    def test_only_paired_related_tests_enter_body_review(self):
        source = f'test "related {NAME}" {{ assert true }}'
        self.assertEqual(list(repeated_bodies.bodies(FILE, source)), [])
        with self.assertRaisesRegex(ValueError, "literal-only"):
            repeated_bodies.inventory([(FILE, source)], {NAME: "django"}, {NAME}, additional=METHODS)


if __name__ == "__main__":
    unittest.main()
