"""Ensure each generated perturbation reaches the relevant helper."""
import unittest

import helper_controls as controls


class ConsumerTargets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code, cls.expected = controls.build()

    def body(self, label):
        start = self.code.index(f'test "{label.removeprefix("briar.")}"')
        return self.code[start:self.code.index("\n}", start) + 2]

    def variants(self, suffix):
        label, = (name for name in self.expected if name.startswith("briar.alter ") and name.endswith(suffix))
        *_, old, new, recorded, site, phase = self.expected[label]
        self.assertEqual(phase, "alter")
        self.assertEqual(site, recorded)
        file, line = site.split(":")
        self.assertEqual(file, controls.OUTPUT)
        assertion = self.code.splitlines()[int(line) - 1].strip()
        before = self.body(label.replace("briar.alter ", "briar.preserve "))
        after = self.body(label)
        self.assertIn(assertion, before)
        self.assertIn(assertion, after)
        self.assertEqual(before.replace('test "preserve ', 'test "alter ').replace(old, new), after)
        return before, after, assertion

    def test_secondary_username_checks(self):
        for suffix, expected in (("test_other_create_with_suggested_username", "original"),
                                 ("test_other_no_suggestion", '"other"')):
            before, after, assertion = self.variants(suffix)
            self.assertEqual(assertion, f"assert control_has_username(other,{expected})?")
            self.assertEqual(before.count('("Email address: ","")'), 2)
            self.assertEqual(after.count('("Email address: ","")'), 2)
            self.assertEqual(after.count('","replacement")'), 1)
            self.assertLess(after.index('","replacement")'), after.index(assertion))
            self.assertLess(after.index(assertion), after.index(f'check_provisioned(other,{expected},"",true)?'))

    def test_query_count_change_occurs_inside_nested_callback(self):
        before, after, assertion = self.variants(controls.QUERY_CALLBACK)
        self.assertEqual(before.count("client.get(url)?"), 2)
        self.assertEqual(after.count("client.get(url)?"), 3)
        self.assertEqual(before.partition("\n")[2].partition("assert_num_queries(2,|| {")[0],
                         after.partition("\n")[2].partition("assert_num_queries(2,|| {")[0])
        self.assertIn("3 != 2 : 3 queries executed, 2 expected", assertion)

    def test_moved_instrumentation_is_rejected(self):
        for suffix in [*controls.USERNAME, controls.QUERY_CALLBACK]:
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                controls.instrument("unrelated method", suffix)


if __name__ == "__main__":
    unittest.main()
