"""Coverage documentation must account for each named or partial area once."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

from port_report import coverage_document, verify_document
from outstanding import build, observations


class CoverageDocumentTests(unittest.TestCase):
    def setUp(self):
        self.areas = {
            "test_client": Counter(ported=2, partial=1, unreviewed=5),
            "test_client_regress": Counter(ported=1),
            "utilities": Counter(partial=4),
            "pending": Counter(unreviewed=6),
        }
        self.header = "intro\n### Areas with native adaptations\n"
        self.footer = "\n\nOf the 3 methods, one is inherited.\n"
        self.text = coverage_document(self.header + "old rows" + self.footer, self.areas)

    def test_idempotent(self):
        self.assertEqual(self.text, coverage_document(self.text, self.areas))
        self.assertTrue(self.text.startswith(self.header))
        self.assertTrue(self.text.endswith(self.footer))
        self.assertEqual(self.text.count("| `test_client` | 2 | 1 | 6 | 8 |"), 1)
        self.assertEqual(self.text.count("| `test_client_regress` | 1 | 0 | 0 | 1 |"), 1)
        self.assertIn("| `utilities` | 0 | 4 | 4 | 4 |", self.text)
        self.assertNotIn("pending", self.text)
        self.assertIn("16 unresolved in the core suite", self.text)
        self.assertNotIn("0 known gaps", self.text)

    def test_check_and_repair(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "porting.md"
            row = "| `test_client_regress` | 1 | 0 | 0 | 1 |\n"
            for replacement in ("", row * 2, row.replace("1", "3")):
                with self.subTest(replacement=replacement):
                    path.write_text(self.text.replace(row, replacement))
                    with self.assertRaises(ValueError):
                        verify_document(self.areas, path=path)
                    verify_document(self.areas, write=True, path=path)
                    verify_document(self.areas, path=path)
                    self.assertEqual(path.read_text(), self.text)

    def test_missing_boundaries(self):
        for text in ("unrelated", self.header, self.header + self.text):
            with self.assertRaises(ValueError):
                coverage_document(text, self.areas)


class OutstandingTests(unittest.TestCase):
    def test_partial_and_pending_are_never_counted_as_complete(self):
        names = ("real", "pending", "related", "optional", "missing")
        inventory = [dict(source_name=n, area="area", upstream=n) for n in names]
        index = {"real": ("django", "ok.blood", 1), "pending": ("pending", "wip.blood", 2),
                 "related": ("related", "partial.blood", 3), "optional": ("pending-related", "wip.blood", 4)}
        sqlite = observations([dict(defining_method="pending", python=state)
                               for state in ("skipped", "passed", "expected failure")])
        areas, text, counts = build(inventory, index, sqlite, {"related": "passed"}, {})
        self.assertEqual(areas["area"], Counter(ported=1, unreviewed=3, partial=1))
        self.assertEqual(counts, {"all": 4, "reference_pass": 2})
        self.assertNotIn("ok.blood", text)
        self.assertIn("pending,unreviewed,passed,unobserved,wip.blood,2", text)
        self.assertIn("related,partial,unobserved,passed,partial.blood,3", text)
        self.assertIn("optional,unreviewed,unobserved,unobserved,wip.blood,4", text)
        self.assertIn("missing,unreviewed,unobserved,unobserved,,,missing", text)

    def test_reject_inconsistent_inventory(self):
        item = dict(source_name="a", area="area", upstream="a")
        with self.assertRaises(ValueError):
            build([item, item], {}, {}, {}, {})
        with self.assertRaises(ValueError):
            build([item], {"b": ("django", "b.blood", 2)}, {}, {}, {})


if __name__ == "__main__":
    unittest.main()
