"""Cross-check Blood extension labels and inclusion in the combined report."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import postgres_report as reports
from postgres_report import optional_ports as opt
import repeated_bodies
import review_dashboard


NAME = "files.tests.GetImageDimensionsTests.test_invalid_image"
FILE = Path("images_tests.blood")
ENTRY = {NAME: ("pending-related", "core_tests.blood", 2)}
INDEX = {NAME: (str(FILE), 1)}
TITLE = f'test "images {NAME}"'
BODY = ' {\n    assert read_dimensions(data) == .None\n}\n'


class OptionalChecks(unittest.TestCase):
    def test_scoped_labels(self):
        actual, manifest = opt.selection("images", ENTRY, {FILE: TITLE + BODY})
        self.assertEqual(actual, INDEX)
        self.assertEqual(manifest, ["briar.images " + NAME])
        for title in ("django", "yaml", "jinja", "related", "postgres", "pending-related"):
            with self.assertRaises(ValueError):
                opt.selection("images", ENTRY, {FILE: TITLE.replace("images ", title + " ") + BODY})
        for invalid in ("", "test x", (TITLE + BODY) * 2, TITLE.replace("files", "other") + BODY):
            with self.assertRaises(ValueError):
                opt.selection("images", ENTRY, {FILE: invalid})
        with self.assertRaises(ValueError):
            opt.selection("images", {NAME: ("django", "core.blood", 3)}, {FILE: TITLE + BODY})

    def test_reference_including_inherited_cases(self):
        self.assertEqual(opt.cases_for("images", INDEX), {NAME: NAME})
        with self.assertRaises(ValueError):
            opt.cases_for("yaml", INDEX)
        child = "subclass.test_invalid_image"
        expected = {"cases": {NAME: NAME, child: NAME}}
        passed = [dict(runtime_name=label, defining_method=NAME, python="passed") for label in (NAME, child)]
        opt.verify_cases("images", expected, passed, [])
        for rows in (passed[:1], passed + passed, [passed[0], dict(passed[1], defining_method=child)]):
            with self.assertRaises(ValueError):
                opt.verify_cases("images", expected, rows, [])
        with self.assertRaises(ValueError):
            opt.verify_cases("images", expected, [passed[0], dict(passed[1], python="skipped")],
                             [(child, NAME, "no library")])

    def test_full_manifest_in_both_modes(self):
        with patch.object(opt.ports, "validate_report", side_effect=[{"x"}, {"y"}]):
            with self.assertRaises(ValueError):
                opt.verify_native(Path("/unused"), ["x"])
        with patch.object(opt.ports, "validate_report", return_value={"x", "y"}) as check:
            opt.verify_native(Path("/unused"), ["x", "y"])
            self.assertEqual([c.args[2] for c in check.call_args_list], ["release", "asan"])

    def test_private_stage_rejects_production_shadowing(self):
        with tempfile.TemporaryDirectory() as work, patch.object(opt, "ROOT", Path(work)):
            folder = Path(work) / "images"
            folder.mkdir()
            (folder / "package.blood").touch()
            with self.assertRaises(ValueError):
                opt.inputs("images")
            (folder / "package.blood").unlink()
            (folder / "auth.blood").touch()
            with self.assertRaises(ValueError):
                opt.inputs("images")

    def test_join_and_body_review(self):
        groups = {"images": INDEX}
        header = "method,status,django_sqlite,django_postgres\n"
        line = f"{NAME},unreviewed,skipped,skipped\n"
        self.assertEqual(reports.combine(header + line, {}, extensions=groups)[0], header)
        with self.assertRaises(ValueError):
            reports.combine(header + line, {}, extensions={"yaml": INDEX, **groups})
        with self.assertRaises(ValueError):
            reports.combine(header + line.replace("skipped", "passed"), {}, extensions=groups)
        with self.assertRaises(ValueError):
            reports.combine(header + line, {}, extensions={"other": INDEX})
        entry = dict(source_name=NAME, status="unreviewed", upstream="django")
        recorded, = review_dashboard.named_rows([entry], {}, {}, [], [], extensions=groups)
        self.assertEqual(recorded[1:4], ("images", "images/" + str(FILE), "1"))
        with self.assertRaisesRegex(ValueError, "literal-only"):
            repeated_bodies.inventory([(str(FILE), TITLE + ' { assert true }')], {NAME: "django"}, {NAME})


if __name__ == "__main__":
    unittest.main()
