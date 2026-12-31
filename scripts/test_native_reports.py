"""Failure cases for the native verification matrix. No compiler required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compatibility"))
import port_status as ports


class WorkspaceReports(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.index = {"example.one": ("django", "case_tests.blood", 1)}
        for mode in ports.ALL_MODES:
            engine = "release" if mode == "release" else "native"
            rows = [
                {"name": name, "observation": {"stop": "Complete", "ran": 1}, "engine": engine}
                for name in ("briar.django example.one", "briar.extra coverage")
            ]
            report = dict(ok=True, failed=0, skipped=0, refused=0, omitted=0, picked=2, passed=2,
                          requested_engine=engine, scope="Workspace", release=mode == "release",
                          sanitizer="none" if mode == "release" else mode, choices=rows)
            (self.root / f"{mode}.json").write_text(json.dumps(report))

    def test_full_command_matrix(self):
        def compiler(argv, *, check, stdout, cwd):
            mode = argv[argv.index("native") + 1][2:]
            self.assertIn(mode, ports.ALL_MODES)
            self.assertEqual(stdout.name, str(target / f"{mode}.json"))
            self.assertEqual(argv[:5], ["blood", "test", "--frozen", "--engine", "native"])
            self.assertEqual(argv[-1], "--json")
            self.assertEqual(cwd, ports.FRAMEWORK)
            self.assertFalse(check)
            stdout.write((self.root / f"{mode}.json").read_bytes())
            return mock.Mock(returncode=0)

        target = self.root / "output"
        target.mkdir()
        with mock.patch.object(ports.subprocess, "run", side_effect=compiler) as run, mock.patch("builtins.print"):
            ports.native(target, ports.ALL_MODES)
            self.assertEqual(run.call_count, 4)
        self.assertEqual(ports.validate_native(target, self.index, ports.ALL_MODES), 2)

    def test_primary_and_extended(self):
        self.assertEqual(ports.validate_native(self.root, self.index), 2)
        self.assertEqual(ports.validate_native(self.root, self.index, ports.ALL_MODES), 2)

    def test_reject_relabelled_sanitizer(self):
        path = self.root / "tsan.json"
        path.write_bytes((self.root / "ubsan.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "tsan instrumentation"):
            ports.validate_native(self.root, self.index, ports.ALL_MODES)

    def test_identical_totals_cannot_hide_a_different_regression(self):
        path = self.root / "ubsan.json"
        report = json.loads(path.read_text())
        report["choices"][1]["name"] = "briar.unrelated"
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "selected different tests"):
            ports.validate_native(self.root, self.index, ports.ALL_MODES)

    def test_must_select_both_primary_configurations(self):
        with self.assertRaises(ValueError):
            ports.validate_native(self.root, self.index, ("release",))

    def test_reject_partial_workspace_or_nonpassing_verdict(self):
        path = self.root / "tsan.json"
        original = json.loads(path.read_text())
        for field in ("skipped", "failed", "omitted", "refused", "scope"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                path.write_text(json.dumps({**original, field: "module" if field == "scope" else 1}))
                ports.validate_native(self.root, self.index, ports.ALL_MODES)


if __name__ == "__main__":
    unittest.main()
