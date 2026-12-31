"""Counting rules for Django executions and the Blood source join."""
import hashlib
import unittest

from runtime_report import additional_passes, aggregate, restore_postgres


def method(state="unreviewed"):
    return {"area": "demo", "status": state, "upstream": "source"}


def case(label, definition, outcome="passed"):
    return {"runtime_name": label, "defining_method": definition, "python": outcome}


class RuntimeAuditTests(unittest.TestCase):
    def test_combining_backends_counts_definitions_once_and_retains_partial_status(self):
        methods = {"A.test": method("partial"), "B.test": method("ported"), "C.test": method()}
        sqlite = [case("A.test", "A.test", "skipped"), case("B.test", "B.test")]
        postgres = [case("A.test", "A.test"), case("B.test", "B.test"), case("C.test", "C.test")]
        for observations in (sqlite + postgres, postgres + sqlite):
            areas, unmatched, missing = aggregate(observations, methods)
            self.assertFalse(unmatched)
            self.assertEqual(areas["demo"], {"source": 3, "passed": 3, "ported": 1, "outstanding": 2})
            self.assertEqual(missing, [("A.test", "partial", "A.test", "source"),
                                       ("C.test", "unreviewed", "C.test", "source")])

    def test_additional_cases_require_an_actual_new_passing_definition(self):
        main = [case("A.test", "Base.test"), case("Only.test", "Only.test", "skipped")]
        first = [case("B.test", "Base.test"), case("Y.test", "Only.test"),
                 case("C.test", "C.test", "expected failure"), case("Setup", "", "fixture skipped")]
        second = [case("X.test", "Only.test"), case("D.test", "D.test", "skipped")]
        self.assertEqual(additional_passes(main, [first, second]), {"Only.test": "X.test"})
        self.assertEqual(additional_passes(main, [second, first]), {"Only.test": "X.test"})

    def test_backend_change_requires_same_label_owner_and_serialized_result(self):
        base = [case("A.test", "Base.test", "skipped"), case("B.test", "B.test")]
        extra = case("A.test", "Base.test")
        raw = b"runtime_name,defining_method,python\nA.test,Base.test,passed\nB.test,B.test,passed\n"
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(restore_postgres(base, [extra], digest), [extra, base[1]])
        self.assertEqual(base[0]["python"], "skipped")
        for changes in ([], [extra, extra], [base[0]], [case("A.test", "Other.test")], [case("Unknown", "X")]):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                restore_postgres(base, changes, digest)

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
