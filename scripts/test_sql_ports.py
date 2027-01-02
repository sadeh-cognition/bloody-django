"""Checks for misleading replacement or execution records."""
import hashlib
import unittest

from check_sql_ports import reconcile, verify


def source(text="assert query.count(mut db)? == 2"):
    return False, "framework/sql_rows_tests.blood", 5, text, "django"


class SQLChecks(unittest.TestCase):
    def setUp(self):
        self.old = {"example": {"upstream": "django", "source": "framework/a_tests.blood",
                                "body_sha256": hashlib.sha256(b"old").hexdigest()}}
        self.report = dict(scope="Workspace", ok=True, passed=1, picked=1, executed=1, cached=0, failed=0,
                           refused=0, skipped=0, omitted=0, exit_code=0, release=True,
                           requested_engine="release", sanitizer="none",
                           choices=[dict(name="example", path="test.blood", cached=False,
                                         observation=dict(stop="Complete", ran=1, budget_reached=False))])
        self.expected = {"example": "test.blood"}

    def test_valid(self):
        self.assertIn("example", reconcile(self.old, {"example": source()}))
        verify(self.report, self.expected, "release")

    def test_repeated_and_screened(self):
        for text in ('assert true', 'let text = "assert hidden"', 'assert db.query("SELECT 1")?.rows.len() == 1'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                reconcile(self.old, {"example": source(text)})
        self.old["copy"] = self.old["example"]
        with self.assertRaises(ValueError):
            reconcile(self.old, {"example": source(), "copy": source()})

    def test_reject_case_mutations(self):
        case = self.report["choices"][0]
        for patch in (dict(name="other"), dict(cached=True), dict(path="elsewhere.blood")):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                verify({**self.report, "choices": [{**case, **patch}]}, self.expected, "release")
        for patch in (dict(stop="Failed"), dict(ran=0), dict(budget_reached=True)):
            mutated = {**case, "observation": {**case["observation"], **patch}}
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                verify({**self.report, "choices": [mutated]}, self.expected, "release")

    def test_reject_totals_and_mode(self):
        for patch in (dict(cached=1), dict(scope="local"), dict(release=False), dict(sanitizer="asan"),
                      dict(executed=0), dict(ok=False), dict(choices=self.report["choices"] * 2)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                verify({**self.report, **patch}, self.expected, "release")


if __name__ == "__main__":
    unittest.main()
