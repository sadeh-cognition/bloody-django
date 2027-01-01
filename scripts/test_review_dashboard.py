"""Check evidence reconciliation and safe export of the offline review."""
from pathlib import Path
import tempfile
import unittest

import review_dashboard as dashboard


def entry(name, status="ported"):
    return {"source_name": name, "status": status, "upstream": "https://github.com/django/django/",
            "native_file": "core_tests.blood", "line": "1"}


class TestReview(unittest.TestCase):
    def test_isolated_adapters_and_review_overlap(self):
        names = list(dashboard.named_rows(
            [entry("core"), entry("pg", "pending"), entry("gis", "pending"), entry("open", "partial")],
            {"pg": ("pg_tests.blood", 18)}, {"gis": ("geo_tests.blood", 53)},
            [{"method": "open"}], [{"method": "pg"}]))
        self.assertEqual([r[2] for r in names], [
            "framework/core_tests.blood", "gis/geo_tests.blood", "postgres/pg_tests.blood"])
        self.assertEqual(names[2][-1], "Repeated body")

    def test_literal_audit_has_own_tab_and_source(self):
        item = {"review": "literals-3faacd3", "method": "a.b", "status": "unreviewed",
                "source": "framework/f.blood", "line": "15", "upstream": "django",
                "finding": "literal-only check", "implementation": "", "previous_source": "prior"}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fixture = dict(item, review="fixtures-09cfa47", method="x.y", finding="fixture check")
            recheck = dict(item, review="rechecks-ecff000", method="f.g", finding="legacy test")
            dashboard.render(root, "1afcdef", [], [item, fixture, recheck], [], [])
            html = (root / "index.html").read_text(encoding="utf-8")
            self.assertIn("<button>Literal checks</button>", html)
            self.assertIn("<button>Fixture checks</button>", html)
            self.assertIn("<button>Rechecked methods</button>", html)
            self.assertIn('[7,"f.g","unreviewed","framework/f.blood","15","django",'
                          '"legacy test","","prior"]', html)
            self.assertIn('[6,"x.y","unreviewed","framework/f.blood","15","django",'
                          '"fixture check","","prior"]', html)
            self.assertIn('[5,"a.b","unreviewed","framework/f.blood","15","django",'
                          '"literal-only check","","prior"]', html)

    def test_rejects_missing_or_double_credit(self):
        for pg, pending, flagged in (({}, [], []), ({"x": ("test", 2)}, [{"method": "x"}], []),
                                     ({}, [{"method": "x"}], [{"method": "x"}])):
            with self.subTest(pg=pg, pending=pending, flagged=flagged), self.assertRaises(ValueError):
                list(dashboard.named_rows([entry("x", "pending")], pg, {}, pending, flagged))
        with self.assertRaises(ValueError):
            list(dashboard.named_rows([entry("x")], {"x": ("test", 2)}, {}, [], []))

    def test_html_data_is_inert_and_bad_revisions_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = [("a.b", "core", "framework/a.blood", "4", "</script><p>oops", "No match")]
            with self.assertRaises(ValueError):
                dashboard.render(root, "<tag>", [], [], [], data)
            dashboard.render(root, "1afcdef", [], [], [], data)
            html = (root / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("</script><p>oops", html)
            self.assertEqual(dashboard.records(root, "named-adaptations")[0]["method"], "a.b")


if __name__ == "__main__":
    unittest.main()
