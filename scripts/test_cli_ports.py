"""CLI credit requires complete native evidence and direct references."""
import unittest

import postgres_report as reports
import review_dashboard
from postgres_report import cli_ports as cli


class CommandLineEvidence(unittest.TestCase):
    def test_require_exact_results(self):
        cases = cli.original_cases()
        self.assertEqual(len(cases), 8)
        self.assertEqual(cases[cli.LEGACY], cli.LEGACY)
        self.assertEqual(cli.summary(cases)['legacy_python'], '3.11.14')
        index = {name: ("related", file, i) for i, (name, file) in enumerate(cli.FILES.items(), 1)}
        rows = {name: dict(status="partial", native_file=file, line=str(line), release="pass", asan="pass")
                for name, (_, file, line) in index.items()}
        self.assertEqual(cli.paired(index, rows).keys(), cli.FILES.keys())
        name = next(iter(index))
        for field in ("status", "native_file", "line", "asan", "release"):
            with self.assertRaises(ValueError):
                cli.paired(index, {**rows, name: {**rows[name], field: ""}})
        for kind in ("pending-related", "django"):
            with self.assertRaises(ValueError):
                cli.paired({**index, name: (kind, cli.FILES[name], 1)}, rows)
        with self.assertRaises(ValueError):
            cli.paired({}, {})

    def test_combined_and_dashboard(self):
        name = next(iter(cli.FILES))
        file = cli.FILES[name]
        lookup = {name: (file, 42)}
        header = "method,status,django_sqlite,django_postgres\n"
        row = name + ",partial,skipped,skipped\n"
        self.assertEqual(reports.combine(header + row, {}, cli=lookup)[0], header)
        for malformed in ("", row * 2, row.replace("partial", "ported"), row.replace("skipped", "passed")):
            with self.assertRaises(ValueError):
                reports.combine(header + malformed, {}, cli=lookup)
        with self.assertRaises(ValueError):
            reports.combine(header + row, lookup, cli=lookup)
        entry = dict(source_name=name, status="partial", upstream="django")
        recorded, = review_dashboard.named_rows([entry], {}, {}, [], [], cli=lookup)
        self.assertEqual(recorded[1:4], ("cli", "framework/" + file, "42"))


if __name__ == "__main__":
    unittest.main()
