"""Source comparison distinguishes duplicate checks without issuing credit."""
import tempfile
from pathlib import Path
import unittest

import review_matches as audit


class CompareTests(unittest.TestCase):
    def group(self, source, lines=(1, 3)):
        signatures = audit.signatures(source)
        rows = [{"body_sha256": "a", "group_size": "2", "method": n, "upstream": n}
                for n in ("A.test_x", "A.test_y")]
        index = {r["method"]: {"file": "tests.py", "line": line, "upstream": r["method"]}
                 for r, line in zip(rows, lines, strict=True)}
        return [r["django_syntax"] for r in audit.compare(rows, index, {"tests.py": signatures})]

    def test_docstrings_and_declaration_names_do_not_change_check(self):
        src = b'def test_x():\n "x"\n assert a()\ndef test_y():\n "y"\n assert a()\n'
        self.assertEqual(self.group(src, (1, 4)), ["matching"] * 2)

    def test_behavior_decorators_arguments_and_async_still_count(self):
        for other, line in ((b"def test_y(): assert b()", 3), (b"async def test_y(): assert a()", 3),
                            (b"@skip\ndef test_y(): assert a()", 4), (b"def test_y(arg): assert a()", 3)):
            with self.subTest(other=other):
                self.assertEqual(self.group(b"def test_x():\n assert a()\n" + other, (1, line)),
                                 ["different"] * 2)

    def test_wrong_lines_and_names_are_errors(self):
        for lines in ((1, 4), (1, 1)):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                self.group(b"def test_x():\n assert a()\ndef test_y(): pass", lines)

    def test_unverified_archive_never_parsed(self):
        with tempfile.TemporaryDirectory() as d:
            archive = Path(d) / "django.tar.gz"
            archive.write_bytes(b"not the sdist")
            with self.assertRaisesRegex(ValueError, "uv.lock"):
                audit.load_sources(archive, {"tests/a.py"})


if __name__ == "__main__":
    unittest.main()
