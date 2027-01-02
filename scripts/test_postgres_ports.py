"""Backend claims need successful live and native runs on both supported versions."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import postgres_report as report
from postgres_report import postgres_ports as pg

METHOD = "queries.test_example.Cases.test_one"
LABELS = {METHOD: ("pg_sample_tests.blood", 2)}
SELECTION = {METHOD: METHOD}
NAMES = ["briar.postgres " + METHOD, "briar.smoke"]


class PostgresEvidence(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        mock_pg = mock.patch.object(pg, "PG", self.directory)
        mock_pg.start()
        self.addCleanup(mock_pg.stop)
        self.source = self.directory / "pg_sample_tests.blood"
        self.source.write_text('test "smoke" { assert run()? }\n'
                               f'test "postgres {METHOD}" {{ assert check()? }}\n')

    def test_manifest_includes_all_literal_cases(self):
        self.assertEqual(pg.native_manifest(), set(NAMES))
        for bad in ('test "smoke" { assert true }', '   test "indented" {}', 'test generated'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.source.write_text('test "smoke" {}\n' + bad)
                pg.native_manifest()

    def test_only_unique_executable_backend_ports(self):
        body = f'test "postgres {METHOD}" {{ assert pg_result()? == expected }}'
        path = self.directory / "pg_sample_tests.blood"
        index = {METHOD: ("pending-related", "stub_tests.blood", 5)}
        self.assertEqual(pg.read_labels({path: "\n" + body}, index, {METHOD}), LABELS)
        for text in (body + "\n" + body, body.replace("pg_result()? == expected", "true"),
                     body.replace(METHOD, "other.test"), " " + body):
            with self.subTest(text=text), self.assertRaises(ValueError):
                pg.read_labels({path: text}, index, {METHOD})
        for kind in ("django", "pending"):
            with self.assertRaises(ValueError):
                pg.read_labels({path: body}, {METHOD: (kind, "file", 2)}, {METHOD})
        with self.assertRaises(ValueError):
            pg.read_labels({path: body}, index, set())

    def test_wrong_version_never_runs_or_publishes_inventory(self):
        spec = importlib.util.spec_from_file_location("pg_runner", pg.ROOT / "postgres/test_pg.py")
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        dest = self.directory / "result.csv"
        dest.write_text("unchanged")
        with mock.patch.object(runner, "output", side_effect=["cid", "127.0.0.1:8888", "170001"]), \
                mock.patch.object(runner.subprocess, "run") as run:
            run.return_value.returncode = 0
            with self.assertRaisesRegex(RuntimeError, "server version"):
                runner.test_db(self.directory, "postgres:16", True, None, "digest", dest)
            self.assertEqual([call.args[0][:2] for call in run.call_args_list],
                             [["docker", "exec"], ["docker", "stop"]])
            self.assertEqual(dest.read_text(), "unchanged")

    def test_every_passing_inherited_case_is_selected(self):
        def row(cls, outcome="passed"):
            return {"runtime_name": f"app.tests.{cls}.test_one", "defining_method": METHOD, "python": outcome}

        rows = [row("First"), row("Other"), row("Skipped", "skipped")]
        reference = {"app.tests.Baseline.test_preexisting"}
        result = pg.select_originals(reference, LABELS, rows)
        self.assertEqual(result, {"app.tests.Baseline.test_preexisting": "app.tests.Baseline.test_preexisting",
                                  "app.tests.First.test_one": METHOD, "app.tests.Other.test_one": METHOD})
        for bad in ([], [rows[-1]], rows + rows[:1]):
            with self.assertRaises(ValueError):
                pg.select_originals(reference, LABELS, bad)
        with self.assertRaises(ValueError):
            pg.select_originals({"app.tests.First.test_one"}, LABELS, rows)

    def test_match_exact_python_methods_and_outcomes(self):
        csv_path = self.directory / "originals.csv"
        header = "runtime_name,defining_method,python\n"
        row = f"{METHOD},{METHOD},passed\n"
        csv_path.write_text(header + row)
        pg.check_originals(csv_path, SELECTION)
        for bad in ("", row * 2, row.replace("passed", "skipped"), row.replace(METHOD, "other", 1),
                    row.replace("passed", "expected failure")):
            csv_path.write_text(header + bad)
            with self.assertRaises(ValueError):
                pg.check_originals(csv_path, SELECTION)

    def test_legacy_replay_is_additive_and_bound_to_the_driver(self):
        both = {**LABELS, **{name: ("pg_legacy_tests.blood", 9) for name in pg.LEGACY_CASES}}
        selected = pg.legacy_selection(both)
        self.assertEqual(len(selected), 2)
        self.assertEqual(selected, {label: label for label in pg.LEGACY_CASES})
        self.assertEqual(pg.legacy_selection(LABELS), {})
        summary = pg.summary("16", "digest", both, SELECTION, NAMES)
        self.assertEqual(summary["python_passed"], 3)
        self.assertEqual(summary["python_methods"], SELECTION)
        self.assertEqual(summary["psycopg2_methods"], selected)
        self.assertEqual(summary["psycopg2_binary"], "2.9.11")
        header = "method,status,django_sqlite,django_postgres\n"
        rows = "".join(f"{key},unreviewed,skipped,skipped\n" for key in selected)
        self.assertEqual(report.combine(header + rows, selected)[0], header)
        with self.assertRaises(ValueError):
            report.combine(header + rows.replace("skipped,skipped", "skipped,passed"), selected)
        with self.assertRaises(ValueError):
            report.combine(header + f"{METHOD},unreviewed,skipped,skipped\n", LABELS)

    def test_release_and_asan_exact_test_sets(self):
        for release, sanitized in ((NAMES[:1], NAMES[:1]), (NAMES[1:], NAMES[1:]), (NAMES, NAMES[:1]), (NAMES, NAMES[1:])):
            with mock.patch.object(pg.ports, "validate_report", side_effect=[set(release), set(sanitized)]), \
                    self.assertRaises(ValueError):
                pg.check_blood(self.directory, LABELS)
        with mock.patch.object(pg.ports, "validate_report", return_value=set(NAMES)):
            self.assertEqual(pg.check_blood(self.directory, LABELS), NAMES)

    def test_stale_source_or_version_is_rejected(self):
        def dest(version):
            return self.directory / f"{version}.json"

        with mock.patch.object(pg, "report_path", side_effect=dest), \
                mock.patch.object(pg, "selection", return_value=(LABELS, SELECTION)), \
                mock.patch.object(pg, "source_hash", return_value="source"):
            for version in pg.VERSIONS:
                dest(version).write_text(json.dumps(pg.summary(version, "source", LABELS, SELECTION, NAMES)))
            self.assertEqual(pg.audit(), LABELS)
            good = json.loads(dest("16").read_text())
            for key, value in (("source_sha256", "stale"), ("asan_passed", 0), ("postgres", "17"),
                               ("python_methods", {"other": METHOD}), ("methods", []), ("native_tests", NAMES[1:])):
                dest("16").write_text(json.dumps({**good, key: value}))
                with self.assertRaises(ValueError):
                    pg.audit()

            for version in pg.VERSIONS:
                dest(version).write_text(json.dumps(pg.summary(version, "source", LABELS, SELECTION, NAMES[:1])))
            with self.assertRaises(ValueError):
                pg.audit()

    def test_historical_review_never_credits_a_pending_or_incomplete_case(self):
        old = [("review", [{"method": METHOD, "upstream": "original", "before": "old"}])]
        core = {METHOD: {"upstream": "original", "status": "unreviewed", "native_file": "core.blood",
                         "line": "1", "release": "", "asan": "", "python": ""}}
        render = report.replacement_report.render
        output, counts = render(old, core, {}, {METHOD})
        self.assertIn("framework/core.blood,1,,,,old", output)
        self.assertEqual(counts["review"], {"open": 1})
        direct, counts = render(old, core, LABELS, set())
        self.assertIn("postgres/pg_sample_tests.blood,2,pass,pass,pass", direct)
        self.assertEqual(counts["review"], {"adapted": 1})
        with self.assertRaises(ValueError):
            render(old, core, LABELS, {METHOD})
        with self.assertRaises(ValueError):
            render(old, {}, {}, {METHOD})
        core[METHOD]["release"] = "pass"
        with self.assertRaises(ValueError):
            render(old, core, {}, {METHOD})
        core[METHOD]["status"] = "ported"
        with self.assertRaises(ValueError):
            render(old, core, {}, set())
        core[METHOD].update({"asan": "pass", "python": "pass"})
        self.assertEqual(render(old, core, {}, set())[1]["review"], {"adapted": 1})
        with self.assertRaises(ValueError):
            render(old, core, LABELS, set())

    def test_combined_totals_do_not_claim_sqlite_or_missing_cases(self):
        header = "method,django_sqlite,django_postgres\n"
        pg_only = f"{METHOD},skipped,passed\n"
        other = "example.other,passed,passed\n"
        result, counts = report.combine(header + pg_only + other, LABELS)
        self.assertEqual(result, header + other)
        self.assertEqual(counts, {"open": 1, "applicable": 1})
        for source in (header, header + pg_only * 2, header + pg_only.replace("skipped", "passed"),
                       header + pg_only.replace("passed", "skipped")):
            with self.assertRaises(ValueError):
                report.combine(source, LABELS)


if __name__ == "__main__":
    unittest.main()
