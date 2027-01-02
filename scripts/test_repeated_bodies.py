"""The duplicate audit supplements, and never grants, port credit."""
import csv
import hashlib
from pathlib import Path
import tempfile
import unittest

import repeated_bodies as review


class BodyReview(unittest.TestCase):
    def test_retired_assertion_cannot_reclaim_its_method(self):
        old = 'assert detect_fixture_format("articles.json") == "json"'
        retired = {"the_loader": hashlib.sha256(old.encode()).hexdigest()}
        source = f'test "django the_loader" {{\n     {old}   \n}}'
        with self.assertRaisesRegex(ValueError, "retired assertion restored for the_loader"):
            review.inventory([("app", source)], {"the_loader": "url"}, {"the_loader"}, retired=retired)
        # Reusing a legitimate format assertion in a format test is fine.
        renamed = source.replace("the_loader", "the_format")
        review.inventory([("app", renamed)], {"the_format": "url"}, {"the_format"}, retired=retired)
        fixed = source.replace(old, "assert load_and_query_database()? == expected()")
        review.inventory([("app", fixed)], {"the_loader": "url"}, {"the_loader"}, retired=retired)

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

    def test_rejects_return_of_reviewed_fixture_only_claims(self):
        for body in ('let r = Reply { closed: true }\nassert r.closed',
                     'let x: Option<str> = .None\nassert x.is_none()',
                     'let f = FormField { name: "test()" }\nassert f.name == "test()"'):
            source = [('source', 'test "django a" {\n' + body + '\n}\n')]
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "fixture-only"):
                review.inventory(source, {"a": "url"}, {"a"}, {"a"})
        # Default constructor and derived equality tests are legitimate where
        # these are themselves the upstream assertion.
        review.inventory(source, {"a": "url"}, {"a"}, {"other"})
        self.assertFalse(review.fixture_only('let r = handler.serve(mut file)?\nassert r.closed'))

    def test_rejects_literal_only_claims(self):
        for body in ('assert true', 'assert "tmp.txt".ends_with(".txt")',
                     'let a = [1,2]\nassert a.len() == 2 // parse_files()',
                     'let a = "doc"\nlet b = "doc"\nassert a == b',
                     'let x: i64 = 1\nx = 2\nassert x == 2'):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "literal-only"):
                src = 'test "django a" {\n' + body + '\n}'
                review.inventory([("source",src)], {"a": "url"}, {"a"})
        self.assertFalse(review.literal_only('assert upload().ends_with(".txt")'))
        self.assertFalse(review.literal_only('let f = field()\nassert f.len() == 1'))

    def test_rejects_both_an_early_and_a_later_retired_assertion(self):
        import hashlib
        old = [hashlib.sha256(code.encode()).hexdigest() for code in ("assert a()", "assert b()")]
        for body in ("assert a()", "assert b()"):
            src = 'test "django a" { ' + body + ' }'
            with self.assertRaisesRegex(ValueError, "retired"):
                review.inventory([("source", src)], {"a": "url"}, {"a"}, retired={"a": old})

    def test_refresh_and_stale_detection(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / "compatibility/reports"
            folder.mkdir(parents=True)
            baseline = Path("compatibility/audits/shared-5083def.csv")
            (root / baseline).parent.mkdir()
            (root / baseline).write_bytes((Path(__file__).resolve().parents[1] / baseline).read_bytes())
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
