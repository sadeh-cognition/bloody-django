"""Regression cases for source context, separate from runtime results."""
import unittest

from review_discovery import contexts, classify


class DiscoveryTests(unittest.TestCase):
    def test_nested_function_and_model_member(self):
        found = contexts(b"""class Case:
    def test_one(self):
        class Model:
            @property
            def test_member(self): return 3
        def test_callback(): return None
""")
        self.assertEqual(found[5], ("test_member", "test_one", "Model", ["property"]))
        self.assertEqual(found[6], ("test_callback", "test_one", "Case", []))
        self.assertEqual(found[2], ("test_one", "", "Case", []))

    def test_decorated_case_and_precedence(self):
        sample = b"""@translation.override(None)
class Example:
    async def test_one(self): pass
"""
        source = contexts(sample)[3]
        row = dict(method="example.Example.test_one", area="example", upstream="url",
                   django_sqlite="unobserved", django_postgres="unobserved")
        self.assertEqual(classify(row, source)[1], "translation decorator")
        self.assertEqual(classify(dict(row, django_sqlite="expected failure"), source)[1], "expected failure")
        with self.assertRaises(ValueError):
            classify(dict(row, method="example.Example.test_wrong"), source)


if __name__ == "__main__":
    unittest.main()
