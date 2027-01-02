"""Mutation reports must identify the predicted assertion in the correct declaration."""
from pathlib import Path
import tempfile
import unittest

import check_pair_mutations as check


class AssertionSiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.first = check.PAIRS["time"][1]
        self.second = check.PAIRS["date"][1]
        self.file = "formats_tests.blood"
        self.path = self.work / self.file
        self.guard = check.FIRST[self.first]
        self.assertEqual(self.guard, check.FIRST[self.second])
        self.path.write_text("".join(
            f'test "django {name}" {{\n    {self.guard}text) else {{ assert false }}\n}}\n'
            for name in (self.first, self.second)
        ))
        self.detail = (f"blood failure: assert failed in briar:briar.django {self.first}"
                       f" ({self.file}:2)")

    def verify(self, detail):
        name = check.PREFIX + self.first
        obs = dict(stop="Failed", detail=detail, ran=1, engine="release")
        case = dict(name=name, path=self.file, engine="release", cached=False, reason="Direct", observation=obs)
        report = dict(requested_engine="release", release=True, scope="Workspace", sanitizer="none",
                      picked=1, executed=1, passed=0, failed=1, cached=0, skipped=0, refused=0, omitted=0,
                      refusals=[], exclusions=[], exit_code=1, ok=False, choices=[case])
        return check.verify(self.work, report, {self.first: self.file}, "release", {self.first: self.guard}, 1)

    def test_exact_site(self):
        self.assertEqual(self.verify(self.detail)["assertions_failed"], [self.first])

    def test_same_guard_in_different_test(self):
        with self.assertRaisesRegex(ValueError, "Unexpected assertion"):
            self.verify(self.detail.replace(":2)", ":5)"))

    def test_wrong_test_in_message(self):
        with self.assertRaisesRegex(ValueError, "Unexpected assertion"):
            self.verify(self.detail.replace(self.first, self.second))

    def test_stale_line(self):
        self.path.write_text("\n" + self.path.read_text())
        with self.assertRaisesRegex(ValueError, "Unexpected assertion"):
            self.verify(self.detail)

    def test_ambiguous_guard(self):
        self.path.write_text(self.path.read_text().replace(self.guard, self.guard + "\n" + self.guard))
        with self.assertRaisesRegex(ValueError, "ambiguous assertion"):
            self.verify(self.detail)

    def test_template_helper(self):
        helper = check.PAIRS["languages"][1]
        self.path.write_text("priv fn check_django_render() {\n    assert actual == step.expected\n}\n")
        expected = f"blood trap: assertion_failed in briar:briar.check_django_render at {self.file}:2"
        self.assertEqual(check.assertion_site(self.work, self.file, helper, check.FIRST[helper]), expected)


if __name__ == "__main__":
    unittest.main()
