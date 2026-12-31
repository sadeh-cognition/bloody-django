"""Coverage documentation must account for each named or partial area once."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

from port_report import coverage_document, verify_document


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


if __name__ == "__main__":
    unittest.main()
