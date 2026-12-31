"""Counting rules for the SQLite execution and Blood source join."""
import unittest
from runtime_report import aggregate


def method(state="unreviewed"):
    return {"area": "demo", "status": state, "upstream": "source"}


def case(label, definition, outcome="passed"):
    return {"runtime_name": label, "defining_method": definition, "python": outcome}


class RuntimeAuditTests(unittest.TestCase):
    def test_inheritance_collapses_to_one_method(self):
        observations = [case("A.test", "Base.test"), case("B.test", "Base.test"),
                        case("C.test", "Base.test", "skipped")]
        areas, unmatched, missing = aggregate(observations, {"Base.test": method()})
        self.assertEqual(areas["demo"], {"source": 1, "passed": 1, "outstanding": 1})
        self.assertFalse(unmatched)
        self.assertEqual(missing, [("Base.test", "unreviewed", "A.test", "source")])

    def test_a_partial_port_still_needs_review(self):
        observations = [case("A.test", "A.test"), case("B.test", "B.test")]
        methods = {"A.test": method("partial"), "B.test": method("ported")}
        areas, _, missing = aggregate(observations, methods)
        self.assertEqual(areas["demo"], {"source": 2, "passed": 2, "outstanding": 1, "ported": 1})
        self.assertEqual(missing, [("A.test", "partial", "A.test", "source")])

    def test_class_skips_and_generated_cases_do_not_imply_a_method_pass(self):
        observations = [case("setUpClass (A)", "", "fixture skipped"), case("Generated.test", "Dynamic.test"),
                        case("B.test", "B.test", "skipped"), case("C.test", "C.test", "expected failure")]
        methods = {name: method() for name in ("A.test", "B.test", "C.test")}
        areas, unmatched, missing = aggregate(observations, methods)
        self.assertEqual(unmatched, {"fixture skipped": 1, "passed": 1})
        self.assertEqual(areas["demo"], {"source": 3, "unobserved": 1, "skipped_only": 1, "expected_only": 1})
        self.assertFalse(missing)


if __name__ == "__main__":
    unittest.main()
