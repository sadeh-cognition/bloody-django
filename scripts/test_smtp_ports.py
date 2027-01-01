"""Regression tests for the optional SMTP source overlay and paired evidence."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from port_report import ports
import smtp_ports as smtp


NAME = "mail.tests.SMTPBackendTests.test_server_open"
STOPPED = "mail.tests.SMTPBackendStoppedServerTests.test_server_stopped"
INDEX = {name: ("pending-related", "pending.blood", 1) for name in (NAME, STOPPED)}
PATH = Path("smtp_backend_tests.blood")
TEST = f'test "django {NAME}" {{ assert backend.open()? }}'
EXTRA = 'test "SMTP keeps the same session" { assert !backend.open()? }'


def verdict(mode, names):
    engine = "release" if mode == "release" else "native"
    return dict(ok=True, scope="workspace", cached=0, failed=0, skipped=0, refused=0, omitted=0,
                requested_engine=engine, release=mode == "release", exit_code=0,
                sanitizer="none" if mode == "release" else mode, picked=len(names), passed=len(names),
                executed=len(names), choices=[dict(name=n, engine=engine,
                    observation=dict(stop="Complete", ran=1)) for n in names])


@contextmanager
def sandbox():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        core, tools = root / "framework", root / "smtp"
        compat = root / "compatibility"
        (compat / "reports").mkdir(parents=True)
        (core / "native").mkdir(parents=True)
        (root / "scripts").mkdir()
        (tools / 'manifest').mkdir(parents=True)
        for path in ("compatibility/uv.lock", "compatibility/pyproject.toml", "compatibility/port_status.py",
                     "compatibility/reports/django-runtime.csv", "compatibility/reports/django-tests.csv",
                     "compatibility/smtp_ports.py", "compatibility/runtime_sqlite.py", "scripts/replay_skips.py",
                     "scripts/replay_settings.py", "framework/package.blood", "framework/package.lock",
                     "framework/native/libsodium.so", "framework/native/libbriar_crypto.so", "framework/blood-lint.json", "framework/mail.blood", "framework/core_tests.blood",
                     "smtp/smtp_backend.blood"):
            (root / path).write_text(path)
        (tools / PATH).write_text(TEST)
        for file in ("package.blood", "package.lock"):
            for folder in ("framework", "smtp/manifest"):
                (root / folder / file).write_bytes((smtp.ROOT / folder / file).read_bytes())
        with mock.patch.multiple(smtp, ROOT=root, TOOLS=tools, __file__=str(compat / "smtp_ports.py")), \
                mock.patch.multiple(ports, HOME=compat, FILES=compat / "reports", FRAMEWORK=core):
            yield root


class SmtpVerification(unittest.TestCase):
    def test_select_unclaimed_direct_definitions_only(self):
        entries, native = smtp.selection(INDEX, {PATH: TEST + "\n" + TEST.replace(NAME, STOPPED)})
        self.assertEqual(entries, {NAME: ("django", str(PATH), 1), STOPPED: ("django", str(PATH), 2)})
        self.assertEqual(native, sorted("briar.django " + n for n in INDEX))
        for kind in ("django", "pending", "related"):
            with self.assertRaises(ValueError):
                smtp.selection({NAME: (kind, "file", 1)}, {PATH: TEST})
        for other in ("mail.tests.BaseEmailBackendTests.test_send", "mail.tests.SMTPBackendTestsBase.test_send",
                      "mail.tests.SMTPBackendTests.test_unclaimed"):
            with self.assertRaises(ValueError):
                index = INDEX if other.endswith("unclaimed") else {other: INDEX[NAME]}
                smtp.selection(index, {PATH: TEST.replace(NAME, other)})

    def test_no_placeholder_alias_or_duplicate_tests(self):
        bad = ({}, {PATH: EXTRA}, {PATH: TEST.replace("django ", "related ")},
               {PATH: TEST, Path("smtp_duplicate_tests.blood"): TEST},
               {PATH: TEST.replace("backend.open()?", "true")},
               {PATH: TEST + "\n" + EXTRA + "\n" + EXTRA},
               {PATH: TEST + "\n" + '// pending-related "' + STOPPED + '"'},
               {Path("smtp.blood"): TEST}, {Path("other_tests.blood"): TEST})
        for files in bad:
            with self.subTest(files=files), self.assertRaises(ValueError):
                smtp.selection(INDEX, files)

    def test_require_exact_runtime_and_source_identity(self):
        cases = [dict(runtime_name=n, defining_method=n, python="passed") for n in INDEX]
        smtp.confirm(INDEX, cases, [])
        for rows, reasons in ((cases[:1], []), (cases + cases[:1], []),
                              ([dict(cases[0], defining_method=STOPPED), cases[1]], []),
                              ([dict(cases[0], python="skipped"), cases[1]], [(NAME, NAME, "missing dependency")]),
                              ([dict(cases[0], python="expected failure"), cases[1]], [])):
            with self.assertRaises(ValueError):
                smtp.confirm(INDEX, rows, reasons)

    def test_precise_staging_and_collision_checks(self):
        with sandbox() as root:
            target = root / "run"
            smtp.prepare(target)
            expected = {"package.blood", "package.lock", "blood-lint.json", "native/libsodium.so", "native/libbriar_crypto.so", "mail.blood",
                        "smtp_backend.blood", PATH.name}
            self.assertEqual({f.relative_to(target).as_posix() for f in target.rglob("*") if f.is_file()},
                             expected)
            for name in expected:
                folder = "smtp" if name.startswith("smtp") else "framework"
                if name.startswith("package."):
                    folder = "smtp/manifest"
                self.assertEqual((target / name).read_bytes(), (root / folder / name).read_bytes())
            with self.assertRaises(FileExistsError):
                smtp.prepare(target)
            for name in ("package.blood", "package.lock", "mail.blood", "core_tests.blood"):
                shadow = root / "smtp" / name
                shadow.touch()
                with self.assertRaises(ValueError):
                    smtp.prepare(root / "bad")
                shadow.unlink()

    def test_cannot_add_permissions_or_swap_locked_sources(self):
        with sandbox() as root:
            smtp.check_manifest()
            for filename in ("package.blood", "package.lock"):
                p = root / "smtp/manifest" / filename
                original = p.read_text()
                p.write_text(original.replace(".Fs", ".Process"))
                with self.assertRaises(ValueError):
                    smtp.prepare(root / "bad")
                p.write_text(original)
            smtp.check_manifest()

    def test_digest_covers_core_overlay_and_replay(self):
        with sandbox() as root:
            initial = smtp.source_hash()
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                with self.subTest(path=path):
                    original = path.read_bytes()
                    path.write_bytes(original + b"\n")
                    self.assertNotEqual(initial, smtp.source_hash())
                    path.write_bytes(original)
            self.assertEqual(initial, smtp.source_hash())

    def test_every_test_must_run_uncached_in_both_modes(self):
        entries, manifest = smtp.selection(INDEX, {PATH: TEST + "\n" + EXTRA})
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for mode in ports.PRIMARY:
                (directory / f"{mode}.json").write_text(json.dumps(verdict(mode, manifest)))
            smtp.verify_native(directory, entries, manifest)
            for mode in ports.PRIMARY:
                path = directory / f"{mode}.json"
                good = path.read_bytes()
                for bad in (dict(verdict(mode, manifest), cached=1),
                            dict(verdict(mode, manifest), scope="reaching"),
                            dict(verdict(mode, manifest), skipped=1),
                            verdict(mode, ["briar.django " + NAME]),
                            verdict(mode, manifest + ["briar.extra"]),
                            verdict("release" if mode == "asan" else "asan", manifest)):
                    path.write_text(json.dumps(bad))
                    with self.assertRaises(ValueError):
                        smtp.verify_native(directory, entries, manifest)
                path.write_bytes(good)

    def test_audit_checks_source_version_manifest_and_counts(self):
        plan = smtp.selection(INDEX, {PATH: TEST})
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(smtp, "plan", return_value=plan), \
                mock.patch.object(smtp, "source_hash", return_value="digest"), \
                mock.patch.object(smtp, "REPORT", Path(tmp) / "summary.json"):
            summary = smtp.summary("digest", *plan)
            smtp.REPORT.write_text(json.dumps(summary))
            self.assertEqual(smtp.audit(), {NAME: (str(PATH), 1)})
            for key, wrong in (("source_sha256", "other"), ("aiosmtpd", "unknown"), ("asan_passed", 0),
                               ("release_passed", 0), ("python_passed", 0), ("methods", []),
                               ("native_tests", [])):
                smtp.REPORT.write_text(json.dumps({**summary, key: wrong}))
                with self.assertRaises(ValueError):
                    smtp.audit()


if __name__ == "__main__":
    unittest.main()
