"""Cross-check platform-dependent execution plans and reject inflated counts."""
import unittest
from unittest.mock import patch

import postgres_report as reports

maria = reports.mariadb_ports
browser = reports.changelist_ports.browser


def outcome(name, status="passed"):
    return dict(runtime_name=name, defining_method=name, python=status)


class Services(unittest.TestCase):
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
