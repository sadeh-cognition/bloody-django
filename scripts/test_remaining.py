"""Prevent the applicability register from turning exceptions into passing cases."""
import ast
import unittest

import check_remaining as checks


class ReviewTests(unittest.TestCase):
    def test_skip_requires_an_unconditional_django_decorator_and_empty_body(self):
        note = {"evidence": "does not apply", "method": "test_skip"}
        valid = '@unittest.skip("does not apply")\ndef test_skip():\n    pass\n'
        checks.check_skip(ast.parse(valid).body[0], note)
        for text in (valid.replace("pass", "assert False"), valid.replace("skip(", "skipUnless("),
                     valid.replace("does not apply", "new reason"), valid.split("\n", 1)[1]):
            with self.assertRaises(ValueError):
                checks.check_skip(ast.parse(text).body[0], note)

    def test_ordinary_skip_or_missing_runtime_is_still_open(self):
        for group, detail in [("Skipped", "No stock backend identified"), ("GIS", "geo-oracle"),
                              ("Runtime", "trace")]:
            note = dict(category=group, detail=detail, method="test")
            self.assertEqual(checks.reason(note), "unresolved comparison")

    def test_distinct_reasons_for_no_standalone_result(self):
        for group, detail, name, reason in [
            ("Discovery", "expected failure", "test1", "expected failure"),
            ("Discovery", "nested definition", "test2", "consumed definition"),
            ("GIS", "decorator-factory", checks.FACTORY, "consumed definition"),
            ("Skipped", "Unconditional sentinel", "test3", "unconditional skip"),
        ]:
            self.assertEqual(checks.reason(dict(category=group, detail=detail, method=name)), reason)


if __name__ == "__main__":
    unittest.main()
