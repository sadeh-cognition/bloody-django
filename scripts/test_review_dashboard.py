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

    def test_mail_source_and_skipped_reference_are_both_required(self):
        name = "mail.tests.SMTPBackendTests.test_server_open"
        header = "method,status,django_sqlite,django_postgres\n"
        rows = header + f"{name},unreviewed,skipped,skipped\n"
        smtp = {name: ("smtp_transport_tests.blood", 18)}
        output, counts = dashboard.reports.combine(rows, {}, smtp=smtp)
        self.assertEqual((output, counts["open"]), (header, 0))
        result, = dashboard.named_rows([entry(name, "unreviewed")], {}, {}, [], [], smtp=smtp)
        self.assertEqual(result[1:4], ("smtp", "smtp/smtp_transport_tests.blood", "18"))
        for bad in (header, rows * 2, rows.replace("skipped", "passed", 1),
                    rows.replace("unreviewed", "partial"), rows.replace("skipped", "unobserved")):
            with self.assertRaises(ValueError):
                dashboard.reports.combine(bad, {}, smtp=smtp)
        with self.assertRaises(ValueError):
            dashboard.reports.combine(rows, smtp, smtp=smtp)
        with self.assertRaises(ValueError):
            dashboard.reports.combine(rows.replace(name, "other.test"), {}, smtp={"other.test": ("x", 1)})
        with self.assertRaises(ValueError):
            list(dashboard.named_rows([entry(name)], {}, {}, [], [], smtp=smtp))

    def test_area_summary_handles_multiple_audits_and_extra_reference_runs(self):
        item = dict(method="app.open", status="unreviewed", blood_file="f.blood", line="1", upstream="django",
                    django_sqlite="skipped", django_postgres="skipped")
        ports = [("app.compiled", "gettext", "gettext/t.blood", "4", "django", "No match"),
                 ("area.flagged", "core", "framework/t.blood", "5", "django", "Repeated body")]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            audits = [dict(method="app.open", review=k) for k in ("placeholders-a", "rechecks-b")]
            dashboard.export_open(root, "1afcdef", [item], audits, {"app.open": ("passed", "", "")})
            (root / "named-adaptations.csv").write_text(
                "method,implementation,source,line,upstream,review\n" +
                "".join(",".join(row) + "\n" for row in ports), encoding="utf-8")
            dashboard.export_areas(root)
            a, b = dashboard.records(root, "area-summary")
            self.assertEqual(a["area"], "app")
            self.assertEqual(a["definitions"], "2")
            for key in ["open", "supplement", "open_audit_findings", "open_placeholders", "named", "gettext"]:
                self.assertEqual(a[key], "1", key)
            self.assertEqual(b["repeated_bodies"], "1")
            with (root / "named-adaptations.csv").open("a") as stream:
                stream.write("app.open,core,t.blood,2,django,No match\n")
            with self.assertRaises(ValueError):
                dashboard.export_areas(root)

    def test_open_placeholder_export_is_distinct_and_excludes_adapted(self):
        item = dict(method="app.open", status="unreviewed", blood_file="f.blood", line="1", upstream="django",
                    django_sqlite="skipped", django_postgres="skipped")
        flag = dict(item, review="placeholders-a", source="framework/f.blood", finding="old", implementation="",
                    previous_source="prior")
        history = [flag, dict(flag, review="fixtures-b"),
                   dict(flag, method="app.closed", status="ported")]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dashboard.render(root, "1afcdef", [item, dict(item, method="app.other")], history, [],
                             [("app.closed", "core", "framework/t.blood", "5", "django", "No match")])
            pending, = dashboard.records(root, "open-placeholders")
            self.assertEqual(pending["method"], "app.open")
            self.assertEqual(pending["audits"], "fixtures-b | placeholders-a")
            self.assertTrue(pending["blood"].endswith("f.blood#L1"))
            self.assertEqual(len(dashboard.records(root, "open-methods")), 2)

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

    def test_original_plan_reconciles_every_method(self):
        plan = dashboard.plan_progress
        baseline, groups = plan.cohort()
        self.assertEqual(len(baseline), 3386)
        self.assertEqual(len(groups), 12)
        names = [(row["method"], "core", "framework/example.blood", 1, "url", "")
                 for row in baseline]
        with self.assertRaises(ValueError):
            plan.reconcile(names[:-1], {})
        with self.assertRaises(ValueError):
            plan.reconcile(names + names[:1], {})
        reason = {"classification": "consumed definition", "upstream": "url", "reviewer": "pending"}
        notes = {names[-1][0]: reason}
        with self.assertRaises(ValueError):
            plan.reconcile(names, notes)
        cases, totals = plan.reconcile(names[:-1], notes)
        self.assertEqual(sum(r["named"] for r in totals), 3385)
        self.assertEqual(sum(r["open"] for r in totals), 1)
        self.assertEqual(cases[-1]["review"], "pending")
        self.assertEqual(cases[-1]["source"], "")
        self.assertEqual(cases[-1]["status"], "consumed definition")
        self.assertNotIn("<tag>", plan.panel([dict(totals[0], feature="<tag>")]))

    def test_strict_result_is_visible_in_the_job_summary(self):
        plan = dashboard.plan_progress
        baseline, groups = plan.cohort()
        named = [(r["method"], "core", "example.blood", 1, "url", "") for r in baseline]
        revision = "1234567890abcdef"
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            plan.export(root, named, {})
            (root / "remaining-review.csv").write_text("classification\n")
            plan.summary(root, revision, named, [], [], 0)
            report = (root / "summary.md").read_text()
            self.assertIn("Strict method check passed", report)
            self.assertIn("no deployment approval", report)
            plan.summary(root, revision, named, [], named[:2], 2)
            self.assertIn("Strict method check failed", (root / "summary.md").read_text())
            with self.assertRaises(ValueError):
                plan.summary(root, revision, named, [], named[:2], 1)
            with self.assertRaises(ValueError):
                plan.summary(root, revision, named[:-1], [1], [], 1)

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
