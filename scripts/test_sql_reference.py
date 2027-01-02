"""The SQL review requires an actual execution of each named upstream definition."""
import unittest

from replay_sql_reference import baseline, validate


class SourceReplay(unittest.TestCase):
    def setUp(self):
        self.target = "queries.tests.ConditionalTests.test_in_list_limit"
        self.row = dict(runtime_name=self.target, defining_method=self.target, python="passed")
        self.event = dict(entries=1, calls={"QuerySet.count": 1}, statements=1)

    def test_inventory(self):
        cases = baseline()
        self.assertIn(self.target, cases)
        self.assertEqual(len(cases), 817)

    def test_complete(self):
        validate([self.target], [self.row], {self.target: self.event})

    def test_missing_extra_or_skipped(self):
        for rows in [[], [self.row, self.row], [dict(self.row, python="skipped")],
                     [dict(self.row, defining_method="other")], [dict(self.row, runtime_name="other")]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                validate([self.target], rows, {self.target: self.event})

    def test_body_and_activity_required(self):
        for changes in (dict(entries=0), dict(entries=2), dict(statements=-1), dict(calls={"QuerySet.get": 0})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate([self.target], [self.row], {self.target: self.event | changes})


if __name__ == "__main__":
    unittest.main()
