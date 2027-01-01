"""Exercise label inventory, conversion safety and reference selection without Blood."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import migrate_pending as migration
from migrate_pending import ports


CASE = Path("example_tests.blood")
HELPERS = Path(migration.REGRESSIONS)
OPTIONAL = Path(migration.OPTIONAL)


class SourceMarkers(unittest.TestCase):
    def index(self, body, names=("example.one",)):
        return ports.index_sources({CASE: body}, set(names))

    def test_exact_locations_and_separate_execution_sets(self):
        names = ("example.direct", "example.partial", "example.todo", "example.optional")
        index = self.index(
            'test "django example.direct" { assert run() }\n'
            'test "related example.partial" { assert helper() }\n'
            '// pending "example.todo"\n'
            '// pending-related "example.optional"\n', names)
        self.assertEqual(index["example.todo"], ("pending", CASE.name, 3))
        self.assertEqual(index["example.optional"], ("pending-related", CASE.name, 4))
        self.assertEqual(ports.native_labels(index), {"briar.django example.direct", "briar.related example.partial"})
        ports.check_reference_set(index, {"example.direct", "example.todo"})

    def test_invalid_or_executable_markers_are_rejected(self):
        for row in ('test "pending example.one" { assert helper() }',
                    'test "pending-related example.one" { assert helper() }',
                    '  test "pending example.one" { assert true }',
                    'test "related example.one" { assert true }',
                    '//pending "example.one"', '// pending "example.one" { assert true }',
                    ' // pending "example.one"', '// pending "example.one'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.index(row)

    def test_marker_cannot_replace_or_shadow_an_existing_case(self):
        marker = '// pending "example.one"'
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.index(marker + '\ntest "django example.one" { assert helper() }')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            ports.index_sources({CASE: marker, OPTIONAL: marker}, {"example.one"})
        with self.assertRaisesRegex(ValueError, "misplaced"):
            ports.index_sources({Path("app.blood"): marker}, {"example.one"})
        with self.assertRaisesRegex(ValueError, "No matching Django"):
            self.index('// pending "example.unknown"')
        with self.assertRaisesRegex(ValueError, "Unmarked Django"):
            self.index("namespace briar\n")

    def test_changing_label_cannot_silently_drop_or_add_a_reference_method(self):
        for marker in ('// pending-related "example.one"', 'test "related example.one" { assert helper() }'):
            with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "Python rerun"):
                ports.check_reference_set(self.index(marker), {"example.one"})
        with self.assertRaisesRegex(ValueError, "Python rerun"):
            ports.check_reference_set(self.index('// pending "example.one"'), set())


class Migration(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        patch = mock.patch.object(ports, "FILES", self.root)
        patch.start()
        self.addCleanup(patch.stop)
        (self.root / "django-tests.csv").write_text(
            "source_name\nexample.one\nexample.two\nexample.three\nexample.four\nexample.five\n")
        (self.root / "django-runtime.csv").write_text(
            "defining_method,python\nexample.one,passed\nexample.two,passed\nexample.three,passed\nexample.four,skipped\n")
        self.sources = {
            CASE: 'test "pending example.one" { assert true }\n'
                  'test "pending example.two" {\n    assert real_helper("}")\n}\n'
                  'test "django example.three" { assert already_replaced() }\n',
            OPTIONAL: 'test "related example.four" { assert HttpResponse.new("ok",200)?.status_code() == 200 }\n'
                      'test "related example.five" { assert partial() }\n',
            HELPERS: 'test "local helper" {\n    assert real_helper("}")\n}\n',
        }

    def test_conversion_is_idempotent_and_preserves_new_ports_and_local_helpers(self):
        updates, counts = migration.plan(self.sources)
        self.assertEqual(counts, {"pending": 2, "pending-related": 1, "django": 1, "related": 1})
        self.assertEqual(updates[CASE], '// pending "example.one"\n// pending "example.two"\n'
                         'test "django example.three" { assert already_replaced() }\n')
        self.assertEqual(updates[OPTIONAL], '// pending-related "example.four"\n'
                         'test "related example.five" { assert partial() }\n')
        self.assertNotIn(HELPERS, updates)
        self.assertEqual(migration.plan(self.sources | updates), ({}, counts))

    def test_marker_only_sources_keep_independent_regressions(self):
        title = migration._STANDALONE[OPTIONAL.name]
        self.sources[OPTIONAL] = self.sources[OPTIONAL].replace("assert partial()", "assert real_helper(\"}\")")
        self.sources[HELPERS] += f'\ntest "{title}" {{\n    assert gettext_helper()\n}}\n'
        updates, counts = migration.plan(self.sources)
        self.assertEqual(counts["pending-related"], 2)
        self.assertIn(f'test "{title}"', updates[OPTIONAL])
        self.assertNotIn(title, updates[HELPERS])
        self.assertIn('test "local helper"', updates[HELPERS])

    def test_loss_of_real_checks_or_adjacent_code_fails_closed(self):
        for body in ('assert new_helper()', 'assert true } test "other" { assert true'):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "preserve or review"):
                migration.plan(self.sources | {CASE: self.sources[CASE].replace("assert true", body)})
        with self.assertRaisesRegex(ValueError, "preserve or review"):
            migration.plan(self.sources | {HELPERS: ""})

    def test_stale_file_aborts_before_writing_and_line_endings_are_preserved(self):
        one, two = self.root / "one", self.root / "two"
        one.write_bytes(b"old\r\n")
        two.write_bytes(b"changed\n")
        sources = {one: "old\n", two: "original\n"}
        updates = {one: "updated\n", two: "updated\n"}
        with self.assertRaisesRegex(ValueError, "Source changed"):
            migration.apply(sources, updates)
        self.assertEqual(one.read_bytes(), b"old\r\n")
        self.assertEqual(two.read_bytes(), b"changed\n")
        migration.apply(sources, {one: "updated\n"})
        self.assertEqual(one.read_bytes(), b"updated\r\n")


if __name__ == "__main__":
    unittest.main()
