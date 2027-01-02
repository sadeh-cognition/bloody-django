"""Cross-check platform-dependent execution plans and reject inflated counts."""
import json
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest.mock import patch

import postgres_report as reports

maria = reports.mariadb_ports
browser = reports.changelist_ports.browser


def outcome(name, status="passed"):
    return dict(runtime_name=name, defining_method=name, python=status)


class Services(unittest.TestCase):
    def test_trace_scope_and_live_receiver(self):
        suite = reports.tracing_ports
        names = sorted(suite.CASES.values())
        cases = [outcome(n) for n in names]
        suite.validate_reference(cases)
        for bad in (cases[:-1], cases + cases[:1], [outcome(names[0], "skipped"), *cases[1:]]):
            with self.assertRaises(ValueError):
                suite.validate_reference(bad)
        trace = json.loads(suite.opt.report("tracing").read_bytes())["observations"]["release"]
        suite.validate_observations(trace)
        trace["lazy"]["raw"][0][1][3] = ""
        with self.assertRaises(ValueError):
            suite.validate_observations(trace)
        header = "method,status,django_sqlite,django_postgres\n"
        source = header + f"{names[0]},unreviewed,passed,passed\n"
        entry = {names[0]: ("trace_tests.blood", 1)}
        self.assertEqual(reports.combine(source, {}, extensions={"tracing": entry})[0], header)
        with self.assertRaises(ValueError):
            reports.combine(source.replace("passed", "skipped"), {}, extensions={"tracing": entry})
        with self.assertRaises(ValueError):
            reports.combine(source, {}, extensions={"images": entry})

    def test_gis_runtime_requires_unobserved_baseline_and_correct_observer(self):
        suite = reports.georuntime_ports
        self.assertEqual(len(suite.CASES), 7)
        data = json.loads(suite.EVIDENCE.read_bytes())
        self.assertEqual(data["python_passed"], 13)
        trace = data["observations"]["release"]
        suite.validate_observations(trace)
        del trace["polygon"]
        with self.assertRaises(ValueError):
            suite.validate_observations(trace)
        name = sorted(suite.CASES)[0]
        source = "method,status,django_sqlite,django_postgres\n"
        row = name + ",unreviewed,unobserved,unobserved\n"
        entry = {name: ("geo_runtime_tests.blood", 1)}
        self.assertEqual(reports.combine(source + row, {}, extensions={"georuntime": entry})[0], source)
        with self.assertRaises(ValueError):
            reports.combine(source + row.replace("unobserved", "skipped"), {}, extensions={"georuntime": entry})
        with self.assertRaises(ValueError):
            reports.combine(source + row, {}, extensions={"images": entry})

    def test_oracle_has_distinct_driver_profiles(self):
        suite = reports.oracle_ports
        profiles = suite.profiles()
        all_methods = sorted(name for methods in profiles.values() for name in methods)
        self.assertEqual(all_methods, suite.labels())
        self.assertEqual(len(profiles["legacy"]), 2)
        self.assertEqual(len(profiles["spatial"]), 4)
        self.assertEqual(len(profiles["ordinary"]), 38)
        names = profiles["legacy"]
        cases = [outcome(n) for n in names]
        suite.validate_reference(cases, names)
        for bad in (cases[:-1], cases + cases[:1], [outcome(names[0], "skipped"), cases[1]],
                    [outcome(profiles["ordinary"][0]), cases[1]]):
            with self.assertRaises(ValueError):
                suite.validate_reference(bad, names)
        header = "method,status,django_sqlite,django_postgres\n"
        source = header + f"{names[0]},unreviewed,skipped,skipped\n"
        entry = {names[0]: ("legacy_tests.blood", 1)}
        self.assertEqual(reports.combine(source, {}, extensions={"oracle": entry})[0], header)
        with self.assertRaises(ValueError):
            reports.combine(source.replace("skipped", "passed"), {}, extensions={"oracle": entry})
        with self.assertRaises(ValueError):
            reports.combine(source, {}, extensions={"images": entry})

    def test_third_party_server_and_method_identity(self):
        suite = reports.thirdparty_ports
        self.assertEqual(len(suite.labels()), 3)
        kind = "clickhouse"
        name, = suite.CASES[kind]
        file = name.rsplit(".", 2)[0].replace(".", "/") + ".py"
        columns = "method,backend,version,driver_version,source,outcome\n"
        row = f"{name},{kind},{suite.VERSIONS[kind]},{suite.DRIVERS[kind]},{file},passed\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reference.csv"
            path.write_text(columns + row)
            suite.validate_reference(kind, path)
            for bad in ("", row * 2, row.replace(kind, "firebird"), row.replace("passed", "skipped"),
                        row.replace(file, "other.py"), row.replace(suite.VERSIONS[kind], "1.0")):
                path.write_text(columns + bad)
                with self.assertRaises(ValueError):
                    suite.validate_reference(kind, path)
        source = "method,status,django_sqlite,django_postgres\n"
        source += f"{name},unreviewed,skipped,skipped\n"
        entry = {name: ("database_tests.blood", 1)}
        reports.combine(source, {}, extensions={"thirdparty": entry})
        with self.assertRaises(ValueError):
            reports.combine(source, {}, extensions={"images": entry})

    def test_browser_scope(self):
        names = browser.names()
        rows = [dict(runtime_name=case, defining_method=name, python="passed")
                for case, name in browser.cases(names)]
        browser.confirm(names, rows, [])
        self.assertEqual(len(names), 88)
        self.assertEqual(len(rows), 89)
        with self.assertRaises(ValueError):
            browser.confirm(names, [outcome(n) for n in names], [])
        for bad in (rows[:-1], [*rows, rows[0]], [*rows[:-1], outcome(names[-1], "skipped")],
                    [*rows[:-1], outcome("unexpected")]):
            with self.assertRaises(ValueError):
                browser.confirm(names, bad, [])
        with self.assertRaises(ValueError):
            browser.confirm(names, rows, [[names[0], names[0], "no browser"]])

    def test_maria_replay(self):
        labels, passed = maria.baseline()
        rows = [outcome(n) for n in sorted(passed)]
        skipped = [outcome(n, "skipped") for n in sorted(labels - passed)]
        reasons = [(n, n, "unsupported") for n in labels - passed]
        maria.validate_reference(rows + skipped, reasons)
        for actual, why in (
            (rows + skipped, []),
            (rows[:-1] + skipped, reasons),
            (rows + skipped + rows[:1], reasons),
            ([outcome(rows[0]["runtime_name"], "expected failure"), *rows[1:], *skipped], reasons),
            (rows + [outcome(n) for n in labels - passed], []),
        ):
            with self.assertRaises(ValueError):
                maria.validate_reference(actual, why)

    def test_time_zone_discovery_is_specific(self):
        header = "method,status,django_sqlite,django_postgres\n"
        for name in reports.TIMEZONE_CASES:
            row = f"{name},unreviewed,unobserved,unobserved\n"
            extensions = {"mariadb": {name: ("test.blood", 1)}}
            self.assertEqual(reports.combine(header + row, {}, extensions=extensions)[0], header)
            for wrong in ("skipped", "passed", "expected failure"):
                with self.assertRaises(ValueError):
                    reports.combine(header + row.replace("unobserved", wrong), {}, extensions=extensions)
            with self.assertRaises(ValueError):
                reports.combine(header + row, {}, extensions={"redis": extensions["mariadb"]})
            with self.assertRaises(ValueError):
                reports.combine(header + row.replace(name, "other"), {}, extensions={"mariadb": {"other": 1}})

    def test_decorated_suite(self):
        zoned = reports.zoned_ports
        names = sorted(zoned.labels())
        rows = [outcome(n) for n in names]
        zoned.validate_reference(rows, [])
        self.assertEqual(len(names), 31)
        for actual in (rows[:-1], [rows[0], *rows], [outcome(names[0], "expected failure"), *rows[1:]]):
            with self.assertRaises(ValueError):
                zoned.validate_reference(actual, [])
        table = "method,status,django_sqlite,django_postgres\n"
        source = table + f"{names[0]},partial,unobserved,unobserved\n"
        entry = {names[0]: (zoned.FORM_FILE, 1)}
        self.assertEqual(reports.combine(source, {}, extensions={"zoned": entry})[0], table)
        with self.assertRaises(ValueError):
            reports.combine(source, {}, extensions={"mariadb": entry})
        with self.assertRaises(ValueError):
            reports.combine(source.replace("unobserved", "skipped"), {}, extensions={"zoned": entry})

    def test_decorated_forms_require_both_results(self):
        zoned = reports.zoned_ports
        method = "forms.tests.test_time"
        for mode in ("release", "asan"):
            entry = dict(native_file=zoned.FORM_FILE, line="11", release="pass", asan="pass", status="partial")
            entry[mode] = ""
            with self.assertRaisesRegex(ValueError, "No paired native result"):
                zoned.form_entries({method: ("related", zoned.FORM_FILE, 11)}, {method: entry}, {method})

    def test_sqlite_334_needs_all_four_unmodified_reference_names(self):
        older = reports.oldsqlite_ports
        names = older.labels()
        self.assertEqual(len(set(names)), 4)
        rows = [outcome(name) for name in names]
        older.validate_reference(rows)
        for actual in [rows[:-1], [*rows, rows[0]], [outcome(names[0], "skipped"), *rows[1:]],
                       [dict(rows[0], defining_method=names[1]), *rows[1:]]]:
            with self.assertRaises(ValueError):
                older.validate_reference(actual)
        with self.assertRaisesRegex(ValueError, "Unexpected SQLite"):
            reports.combine("method\n", {}, extensions={"oldsqlite": {"unknown": ("test.blood", 1)}})

    def test_windows_profile_requires_actual_windows_path_semantics(self):
        suite = reports.winpaths_ports
        validate = runpy.run_path(str(suite.DRIVER))["validate"]
        self.assertEqual(validate(suite.REFERENCE), suite.labels())
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "copy"
            shutil.copytree(suite.REFERENCE, target)
            probe = target / "probe.json"
            source = json.loads(probe.read_bytes())
            for key, value in [("platform", "linux"), ("skip_unless", False), ("normcase", "/TEST"),
                               ("test_sha256", "0" * 64), ("python", [3, 10, 0])]:
                with self.subTest(key=key):
                    changed = dict(source, runtime={**source["runtime"], key: value})
                    probe.write_text(json.dumps(changed))
                    with self.assertRaises(ValueError):
                        validate(target)
            probe.write_text(json.dumps(source))
            (target / "results.csv").write_text("")
            with self.assertRaises(ValueError):
                validate(target)

    def test_gdal_denials_require_both_results(self):
        suite = reports.gdal39_ports
        first, second = suite.labels()
        a, b = [f"{n},{n},passed" for n in (first, second)]
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "django.csv"
            header = "runtime_name,defining_method,python\n"
            path.write_text(header + a + "\n" + b + "\n")
            suite.verify_django(path)
            for pair in [[a], [b, b], [a, b.replace("passed", "skipped")], [a, f"{second},{first},passed"]]:
                path.write_text(header + "\n".join(pair) + "\n")
                with self.assertRaises(ValueError):
                    suite.verify_django(path)

    def test_spatial_replays_detect_missing_or_duplicate_passes(self):
        for suite in (reports.postgis_ports, reports.geomysql_ports):
            rows = [outcome(n) for n in suite.labels()]
            def verify(cases):
                if suite is reports.postgis_ports:
                    suite.validate_reference(cases)
                else:
                    suite.validate_reference(cases, [])
            verify(rows)
            for changed in [rows[:-1], [*rows, rows[0]], [*rows[:-1], rows[0]],
                            [*rows[:-1], dict(rows[-1], python="skipped")]]:
                with self.assertRaises(ValueError):
                    verify(changed)

    def test_profile_selection_rejects_unrelated_or_wrong_backend_cases(self):
        for adapter in ("postgis", "mysql80", "maria105", "geomysql", "winpaths", "gdal39"):
            with self.subTest(adapter=adapter), self.assertRaises(ValueError):
                reports.combine("method\n", {}, extensions={adapter: {"unknown": ("test.blood", 1)}})
        source = "method,status,django_sqlite,django_postgres\n"
        name = reports.postgis_ports.labels()[0]
        with self.assertRaises(ValueError):
            reports.combine(source + name + ",unreviewed,skipped,skipped\n",
                            {}, extensions={"postgis": {name: ("test.blood", 1)}})

    def test_watchman_scope(self):
        labels = reports.watchman_ports.labels()
        self.assertEqual(len(labels), 13)
        self.assertTrue(all(label.startswith("utils_tests.test_autoreload.WatchmanReloaderTests.test_")
                            for label in labels))

    def test_manifest_changes(self):
        with patch.object(maria.platform.opt, "report") as path:
            path.return_value.read_bytes.return_value = b'{"methods":["old"]}'
            with self.assertRaisesRegex(ValueError, "Stale"):
                maria.platform.audit("mariadb", lambda: ({"name": ("file", 1)}, {"methods": ["name"]}))


if __name__ == "__main__":
    unittest.main()
