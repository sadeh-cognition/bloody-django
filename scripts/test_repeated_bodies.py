"""The duplicate audit supplements, and never grants, port credit."""
import csv
from pathlib import Path
import tempfile
import unittest

import repeated_bodies as review


class BodyReview(unittest.TestCase):
    def test_detects_reused_code_across_workspaces(self):
        src = ('test "django a" {\n    assert output() == " a "\n}\n'
               '// pending "p"\ntest "related r" { assert output() == " a " }\n'
               'test "django x" { assert output() == "a" }\n')
        pg = 'test "postgres b" { assert output() == " a " }\n'
        text, count = review.inventory([("source", src), ("pg", pg)],
                                       {"a": "u1", "x": "u2", "b": "u3"}, {"a", "x", "b"})
        self.assertEqual(count, 2)
        rows = list(csv.DictReader(text.splitlines()))
        self.assertEqual([(r["method"], r["source"], r["upstream"]) for r in rows],
                         [("a", "source", "u1"), ("b", "pg", "u3")])
        self.assertEqual(rows[0]["body_sha256"], rows[1]["body_sha256"])

    def test_never_drops_missing_duplicate_or_malformed_cases(self):
        for body in ('', 'test "django a" {}', 'test "django a" {\n assert a()',
                     'test "django a" { assert a() }\ntest "django a" { assert b() }',
                     'test "django z" { assert a() }'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                review.inventory([("file", body)], {"a": "url"}, {"a"})

    def test_refresh_and_stale_detection(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / "compatibility/reports"
            folder.mkdir(parents=True)
            (folder / "port-status.csv").write_text("source_name,status,upstream\na,ported,u1\nb,ported,u2\n")
            path = root / "framework/example_tests.blood"
            path.parent.mkdir()
            path.write_text('test "django a" { assert a() }\ntest "django b" { assert a() }')
            self.assertEqual(review.verify(folder, {}, {}, write=True), 2)
            self.assertEqual(review.verify(folder, {}, {}), 2)
            path.write_text('test "django a" { assert a() }\ntest "django b" { assert b() }')
            with self.assertRaisesRegex(ValueError, "Stale"):
                review.verify(folder, {}, {})
            self.assertEqual(review.verify(folder, {}, {}, write=True), 0)


if __name__ == "__main__":
    unittest.main()
