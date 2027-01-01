"""GIS ports require native results and every inherited Django execution."""

from pathlib import Path
import gzip
import tempfile
import unittest
from unittest import mock

import postgres_report as reports
from postgres_report import gis_ports as gis


NAME = gis.LIST + "test01_getslice"
INDEX = {NAME: ("pending-related", "gis_related_tests.blood", 2)}
PATH = Path("geo_tests.blood")
TEST = f'test "django {NAME}" {{ assert coords.get(0)? == 5 }}'
LABELS = {NAME: (str(PATH), 1)}


class TestGISVerification(unittest.TestCase):
    def test_geoapp_fixture_requires_exact_uncompressed_bytes(self):
        with tempfile.TemporaryDirectory() as work:
            packed, fixture = Path(work) / "data.gz", Path(work) / "data.json"
            packed.write_bytes(gzip.compress(b"[]"))
            fixture.write_bytes(b"[]")
            gis.check_geoapp_fixture(packed, fixture)
            fixture.write_bytes(b"[ ]")
            with self.assertRaisesRegex(ValueError, "fixture differs"):
                gis.check_geoapp_fixture(packed, fixture)

    def test_vector_fixture_integrity(self):
        with tempfile.TemporaryDirectory() as work:
            data = Path(work) / "reference"
            fixtures = Path(work) / "fixtures"
            for root in (data, fixtures):
                root.mkdir()
                (root / "invalid").mkdir()
                for suffix in ("shp", "shx", "dbf"):
                    (root / "invalid" / f"emptypoints.{suffix}").write_bytes(b"fixture")
                (root / "texas.dbf").write_bytes(b"fixture")
                for name in ("test_point", "test_poly", "test_vrt", "has_nulls", "cities",
                             "ch-city", "counties", "interstates", "gas_lines"):
                    (root / name).mkdir()
                    (root / name / "data.bin").write_bytes(b"\r\n\0")
            gis.check_vector_fixtures(data, fixtures)
            item = fixtures / "test_poly/data.bin"
            item.write_bytes(b"\n\0")
            with self.assertRaisesRegex(ValueError, "test_poly/data.bin"):
                gis.check_vector_fixtures(data, fixtures)
            item.unlink()
            with self.assertRaisesRegex(ValueError, "inventory"):
                gis.check_vector_fixtures(data, fixtures)
            item.symlink_to(data / "test_poly/data.bin")
            with self.assertRaisesRegex(ValueError, "fixture type"):
                gis.check_vector_fixtures(data, fixtures)

    def test_inheritance_counts_once(self):
        entries, originals, manifest = gis.selection(INDEX, {PATH: TEST + '\ntest "extra" { assert run()? }'})
        self.assertEqual(entries, {NAME: ("django", str(PATH), 1)})
        self.assertEqual(originals, {NAME: NAME, NAME.replace("MixinTest", "MixinTestSingle"): NAME})
        self.assertEqual(manifest, ["briar.django " + NAME, "briar.extra"])

    def test_admin_inherited_cases_require_both_sites(self):
        method = "gis_tests.geoadmin.tests.GeoAdminTest.test_widget_empty_string"
        index = {method: ("pending-related", "gis_related_tests.blood", 2)}
        _, actual, _ = gis.selection(index, {PATH: TEST.replace(NAME, method)})
        self.assertEqual(actual, {method: method, method.replace("GeoAdminTest", "GISAdminTests"): method})

    def test_geoip_requires_all_three_databases(self):
        method = "gis_tests.test_geoip2.GeoLite2Test.test_city"
        index = {method: ("pending-related", "gis_related_tests.blood", 2)}
        _, actual, _ = gis.selection(index, {PATH: TEST.replace(NAME, method)})
        self.assertEqual(actual, {
            method.replace("GeoLite2Test", name): method
            for name in ("GeoLite2Test", "GeoIP2Test", "DBIPLiteTest")
        })

    def test_bad_labels_and_unsupported_methods(self):
        for body in ("", TEST + "\n" + TEST, TEST.replace("django", "pending"),
                     TEST.replace("coords.get(0)? == 5", "true"), TEST.replace(NAME, "other.test_name"),
                     TEST + "\n" + "test dynamic {}"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                gis.selection(INDEX, {PATH: body})
        for kind in ("django", "pending", "related"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                gis.selection({NAME: (kind, "file", 1)}, {PATH: TEST})

    def test_every_native_test_required_in_both_modes(self):
        entries, _, manifest = gis.selection(INDEX, {PATH: TEST})
        with mock.patch.object(gis.ports, "validate_report", side_effect=[manifest, set()]) as validate:
            with self.assertRaisesRegex(ValueError, "asan"):
                gis.verify_native(Path("."), entries, manifest)
            self.assertEqual(validate.call_count, 2)

    def test_reports_require_matching_inputs(self):
        plan = gis.selection(INDEX, {PATH: TEST})
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(gis, "plan", return_value=plan), \
             mock.patch.object(gis, "source_hash", return_value="digest"), \
             mock.patch.object(gis, "EVIDENCE", Path(directory) / "report"):
            report = gis.summary("digest", *plan)
            gis.EVIDENCE.write_text(gis.json.dumps(report))
            self.assertEqual(gis.audit(), LABELS)
            for key, value in [("source_sha256", "different"), ("python_passed", 1), ("asan_passed", 0),
                               ("release_passed", 0), ("methods", []), ("python_methods", {NAME: NAME})]:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    gis.EVIDENCE.write_text(gis.json.dumps({**report, key: value}))
                    gis.audit()

    def test_adapter_cannot_shadow_core_or_another_backend(self):
        header = "method,django_sqlite,django_postgres\n"
        row = NAME + ",unobserved,unobserved\n"
        self.assertEqual(reports.combine(header + row, {}, LABELS)[0], header)
        for text, pg in [(header, {}), (header + row, LABELS), (header + row * 2, {}),
                         (header + NAME + ",passed,unobserved\n", {}),
                         (header + NAME + ",skipped,passed\n", {})]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                reports.combine(text, pg, LABELS)


if __name__ == "__main__":
    unittest.main()
