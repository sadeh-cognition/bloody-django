"""The lexical review is a screen, never a parity verdict."""
import unittest
from audit_test_depth import screen


class DepthTests(unittest.TestCase):
    def test_direct_sql(self):
        self.assertEqual(screen('let c = db_strings(db.query("SELECT * FROM t")?)?'), "direct SQL with basic helpers")
        self.assertFalse(screen('let _ = db.query(q.compile()?)?'))

    def test_strings_comments_and_escapes(self):
        self.assertFalse(screen('let text = "db.query(\\\"hello\\\")" // format_operation_writer(x)'))
        self.assertFalse(screen('let text = r#"schema_create_table_sql()"#'))

    def test_wrapper(self):
        self.assertEqual(screen('assert rewrite_static_asset_url("a", []) == "a"'), "rewrite_static_asset_url")
        self.assertFalse(screen('let output = post_process_static(inputs)?'))

    def test_literal_branch_is_reviewable(self):
        self.assertEqual(screen("if matched {\nassert true\n} else {assert false}"), "literal success branch")


if __name__ == "__main__":
    unittest.main()
