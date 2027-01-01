"""Failure cases for the native verification matrix. No compiler required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compatibility"))
import port_status as ports
from port_report import audit


class TestPortBodies(unittest.TestCase):
    def check(self, body, kind="django"):
        source = f'test "{kind} area.example" {{ {body} }}'
        ports.check_body(source, ports.LABEL.match(source), "case_tests.blood", 1)

    def test_placeholders_cannot_claim_a_port(self):
        for body in ("", "assert true", "assert true; // marker\n", "let soft = true\nassert soft",
                     "let touched = false; assert !touched", 'assert "a" == "a"',
                     "let status: u64 = 200; assert status == 200",
                     'let route = "/test/"; assert route == "/test/"',
                     'assert HttpResponse.new("bad", 403)?.status_code() == 403',
                     "admin_validate_script_settings(AdminScriptEnv { has_settings: true, valid_module: true })?"):
            with self.subTest(body=body):
                with self.assertRaisesRegex(ValueError, "placeholder for area.example"):
                    self.check(body)
                with self.assertRaisesRegex(ValueError, "placeholder for area.example"):
                    self.check(body, "related")
                with self.assertRaisesRegex(ValueError, "cannot execute"):
                    self.check(body, "pending")

    def test_real_implementation_is_exercised(self):
        self.check('let actual = dispatch(req)?; assert actual.status_code() == 403')
        self.check('let initial = true; assert changed(initial)')
        self.check('assert true; assert real_check()')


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
            report = dict(ok=True, failed=0, skipped=0, refused=0, omitted=0, picked=2, passed=2, executed=2, cached=0, exit_code=0,
                          requested_engine=engine, scope="Workspace", release=mode == "release",
                          sanitizer="none" if mode == "release" else mode, choices=rows)
            (self.root / f"{mode}.json").write_text(json.dumps(report))

    def test_full_command_matrix(self):
        def compiler(argv, *, check, stdout, cwd, env):
            self.assertEqual(env["BLOOD_NO_VERDICT_CACHE"], "1")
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

    def test_markers_are_never_native_passes(self):
        index = {"example.one": ("pending", "case_tests.blood", 1),
                 "example.two": ("pending-related", "case_tests.blood", 2)}
        for mode in ports.ALL_MODES:
            path = self.root / f"{mode}.json"
            result = json.loads(path.read_text())
            for kind in ("django", "pending", "pending-related"):
                result["choices"][0]["name"] = f"briar.{kind} example.one"
                path.write_text(json.dumps(result))
                with self.subTest(mode=mode, kind=kind), self.assertRaisesRegex(ValueError, "coverage changed"):
                    ports.validate_report(path, index, mode)
            result["choices"].pop(0)
            result.update(picked=1, passed=1, executed=1)
            path.write_text(json.dumps(result))
        self.assertEqual(ports.validate_native(self.root, index, ports.ALL_MODES), 1)
        (self.root / "django-ports.json").write_text(json.dumps({
            "inventory_sha256": {}, "source_sha256": "source", "labels": ["example.one"],
            "inherited": {}, "django": "5.2.20"
        }))
        (self.root / "django-tests.csv").write_text(
            "source_name,area,upstream\nexample.one,example,url1\nexample.two,example,url2\n")
        (self.root / "template-audit.csv").write_text("source_name,status\n")
        with mock.patch.object(ports, "FILES", self.root), mock.patch.object(ports, "port_index", return_value=index), \
                mock.patch.object(ports, "evidence_hash", return_value="source"), \
                mock.patch.object(ports, "inventory_hashes", return_value={}), mock.patch("builtins.print"):
            self.assertFalse(ports.record(self.root))
            self.assertEqual(audit()["example"], {"unreviewed": 2})
            path = self.root / "port-status.csv"
            text = path.read_text()
            self.assertIn("example.one,unreviewed,case_tests.blood,1,,,pass,", text)
            self.assertIn("example.two,unreviewed,case_tests.blood,2,,,,", text)
            for original, forged in (("1,,,pass,", "1,pass,pass,pass,"), ("2,,,,", "2,,,pass,")):
                path.write_text(text.replace(original, forged))
                with self.assertRaisesRegex(ValueError, "Unmatched test evidence"):
                    audit()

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
        for field in ("skipped", "failed", "omitted", "refused", "scope", "cached", "executed", "exit_code"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                path.write_text(json.dumps({**original, field: "module" if field == "scope" else 1}))
                ports.validate_native(self.root, self.index, ports.ALL_MODES)


if __name__ == "__main__":
    unittest.main()
