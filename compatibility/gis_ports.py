"""Verify the standalone GIS utilities against the locked, unmodified Django tests."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
import urllib.request

import port_status as ports

GIS = ports.HOME.parent / "gis"
CORE = ports.FRAMEWORK / "gis_engine_ext.blood"
EVIDENCE = ports.FILES / "gis-ports.json"
LIST = "gis_tests.geos_tests.test_mutable_list.ListMixinTest."
SCOPES = (
    "gis_tests.test_geoip2.",
    "gis_tests.layermap.tests.",
    "gis_tests.inspectapp.tests.",
    "gis_tests.geo3d.tests.",
    "gis_tests.geogapp.tests.",
    "gis_tests.rasterapp.test_rasterfield.",
    "gis_tests.gis_migrations.",
    "gis_tests.geoadmin.tests.",
    "gis_tests.distapp.tests.",
    "gis_tests.relatedapp.tests.",
    "gis_tests.geoapp.tests.",
    "gis_tests.geoapp.test_functions.",
    "gis_tests.geoapp.test_serializers.",
    "gis_tests.geoapp.test_feeds.",
    "gis_tests.geoapp.test_expressions.",
    "gis_tests.geoapp.test_regress.",
    "gis_tests.geoapp.test_indexes.",
    "gis_tests.geoapp.test_sitemaps.",
    "gis_tests.test_spatialrefsys.",
    "gis_tests.test_gis_tests_utils.FuncTestMixinTests.",
    "gis_tests.test_checks.GISChecksTests.",
    "gis_tests.test_fields.",
    "gis_tests.gdal_tests.tests.GDALTest.",
    "gis_tests.gdal_tests.tests.BindingsTests.",
    "gis_tests.tests.TestPostGISVersionCheck.",
    "gis_tests.tests.TestPostGISBackend.",
    "gis_tests.geos_tests.test_coordseq.GEOSCoordSeqTest.",
    "gis_tests.gdal_tests.test_ds.DataSourceTest.",
    "gis_tests.test_geoforms.SpecializedFieldTest.",
    "gis_tests.test_geoforms.OSMWidgetTest.",
    "gis_tests.test_geoforms.GeometryWidgetTests.",
    "gis_tests.gdal_tests.test_raster.GDALRasterTests.",
    "gis_tests.gdal_tests.test_raster.GDALBandTests.",
    "gis_tests.geos_tests.test_geos_mutation.GEOSMutationTest.",
    "gis_tests.gdal_tests.test_driver.DriverTest.",
    "gis_tests.geos_tests.test_io.GEOSIOTest.",
    "gis_tests.geos_tests.test_geos.GEOSTest.",
    "gis_tests.gdal_tests.test_srs.SpatialRefTest.",
    "gis_tests.test_geoforms.GeometryFieldTest.",
    "gis_tests.gdal_tests.test_geom.OGRGeomTest.",
    "gis_tests.gdal_tests.test_envelope.EnvelopeTest.",
    "gis_tests.test_measure.AreaTest.",
    "gis_tests.test_measure.DistanceTest.",
    LIST,
    "gis_tests.geos_tests.test_geos_limit.GEOSLimitTest.",
)


def fixture_names(root):
    files = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"Unexpected GIS fixture type: {path}")
        if path.is_file():
            files.append(path.relative_to(root).as_posix())
    return files


def check_vector_fixtures(data, fixtures):
    expected = {"texas.dbf", *(f"invalid/emptypoints.{ext}" for ext in ("dbf", "shp", "shx"))}
    for name in ("test_point", "test_poly", "test_vrt", "has_nulls", "cities",
                             "ch-city", "counties", "interstates", "gas_lines"):
        expected.update(f"{name}/{path}" for path in fixture_names(data / name))
    actual = set(fixture_names(fixtures)) - {"raster.tif", "raster.u8", "geoapp.json", "distapp.json", "relatedapp.json", "geogapp.json"}
    if actual != expected:
        raise ValueError(f"GIS vector fixture inventory differs: {sorted(actual ^ expected)}")
    for name in sorted(expected):
        if (fixtures / name).read_bytes() != (data / name).read_bytes():
            raise ValueError(f"GIS fixture differs from Django's test data: {name}")


def check_geoapp_fixture(archive, fixture):
    with gzip.open(archive, "rb") as stream:
        if stream.read() != fixture.read_bytes():
            raise ValueError("GIS application fixture differs from the original Django data")


def source_hash():
    digest = hashlib.sha256()
    for path in [CORE, *sorted(GIS.glob("*.blood")), *sorted(GIS.glob("*.c")),
                 GIS / "package.lock", Path(__file__),
                 ports.HOME / "port_status.py", ports.HOME / "uv.lock"]:
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    for name in fixture_names(GIS / "fixtures"):
        path = GIS / "fixtures" / name
        digest.update(name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def selection(index, sources):
    entries = {}
    manifest = set()
    for path, text in sources.items():
        for number, line in enumerate(text.splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            match = re.match(r'^test "([^"\\]+)"\s*\{', line)
            if not match or not path.name.endswith("_tests.blood") or match[1] in manifest:
                raise ValueError(f"{path}:{number} expected a unique literal test title")
            manifest.add(match[1])
        for match, line in ports.records(path, text):
            kind, name = match.groups()
            if (kind != "django" or name in entries or not name.startswith(SCOPES)
                    or name not in index or index[name][0] != "pending-related"):
                raise ValueError(f"{path}:{line} not an unclaimed GIS method: {name}")
            entries[name] = (kind, path.name, line)
    if not entries:
        raise ValueError("Empty GIS port selection")
    originals = {name: name for name in entries}
    for name in entries:
        if name.startswith("gis_tests.test_geoip2.GeoLite2Test."):
            for subclass in ("GeoIP2Test", "DBIPLiteTest"):
                originals[name.replace(".GeoLite2Test.", f".{subclass}.")] = name
        if name.startswith(LIST):
            originals[name.replace(".ListMixinTest.", ".ListMixinTestSingle.")] = name
        if name.startswith("gis_tests.geoadmin.tests.GeoAdminTest."):
            originals[name.replace(".GeoAdminTest.", ".GISAdminTests.")] = name
    return entries, originals, sorted("briar." + name for name in manifest)


def plan():
    return selection(ports.port_index(), {
        path: path.read_text(encoding="utf-8") for path in sorted(GIS.glob("*.blood"))
    })


SPATIAL_SCOPES = ("gis_tests.geoapp.", "gis_tests.test_spatialrefsys.",
                  "gis_tests.distapp.", "gis_tests.relatedapp.", "gis_tests.geo3d.",
                  "gis_tests.layermap.", "gis_tests.inspectapp.", "gis_tests.gis_migrations.",
                  "gis_tests.geogapp.", "gis_tests.rasterapp.", "gis_tests.geoadmin.")


def run_originals(root, originals):
    # The utility tests include non-spatial-backend checks. Django settings
    # and application state must not leak between the two environments.
    def application(label):
        if not label.startswith(SPATIAL_SCOPES):
            return None
        if label.startswith("gis_tests.test_spatialrefsys."):
            return "gis_tests.geoapp"
        return ".".join(label.split(".")[:2])

    # The applications define different fixtures sharing the name "initial".
    for spatial in dict.fromkeys(map(application, sorted(originals))):
        labels = sorted(n for n in originals if application(n) == spatial)
        if not labels:
            continue
        command = ("import gis_ports, json, sys; from pathlib import Path; "
                   "gis_ports.run_environment(Path(sys.argv[1]), *json.load(sys.stdin))")
        subprocess.run([sys.executable, "-B", "-c", command, str(root)], cwd=ports.HOME,
                       input=json.dumps([labels, spatial]), text=True, check=True)


def run_environment(root, originals, spatial):
    import django
    from django.conf import settings

    sys.path.insert(0, str(root / "tests"))
    libraries = {key: os.environ[key] for key in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH")
                 if key in os.environ}
    if not spatial:
        settings.configure(SECRET_KEY="gis-test-only", INSTALLED_APPS=["django.contrib.gis"],
                           DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3",
                                                  "NAME": ":memory:"}},
                           STATIC_URL="/static/", **libraries)
        django.setup()
        verify_outcomes(originals)
        return

    from django.test.utils import (
        setup_databases, setup_test_environment, teardown_databases, teardown_test_environment,
    )

    libraries = {key: os.environ[key] for key in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH",
                 "SPATIALITE_LIBRARY_PATH") if key in os.environ}
    aliases = ("default", "other") if spatial == "gis_tests.layermap" else ("default",)
    admin = ["django.contrib.contenttypes", "django.contrib.auth", "django.contrib.admin",
             "django.contrib.sessions", "django.contrib.messages"] if spatial == "gis_tests.geoadmin" else []
    # OGR opens an independent, read-only SQLite connection during inspection.
    # Give only this application a disk-backed DB inside the private extraction.
    test_settings = ({"NAME": str(root / "inspectapp-test.sqlite3")}
                     if spatial == "gis_tests.inspectapp" else {})
    settings.configure(
        SECRET_KEY="gis-test-only",
        INSTALLED_APPS=["django.contrib.gis", "django.contrib.sites",
                        "django.contrib.sitemaps", *admin, spatial],
        DATABASES={alias: {"ENGINE": "django.contrib.gis.db.backends.spatialite",
                           "NAME": ":memory:", "TEST": test_settings.copy()} for alias in aliases},
        STATIC_URL="/static/", SITE_ID=1, DEFAULT_AUTO_FIELD="django.db.models.AutoField",
        # Match the source distribution's tests/test_sqlite.py.
        USE_TZ=False,
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}],
        **libraries,
    )
    django.setup()
    setup_test_environment()
    databases = setup_databases(verbosity=0, interactive=False)
    try:
        verify_outcomes(originals)
    finally:
        teardown_databases(databases, verbosity=0)
        teardown_test_environment()


def verify_outcomes(originals):
    suite = unittest.defaultTestLoader.loadTestsFromNames(sorted(originals))

    class Outcomes(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            passed.append(test.id())

    passed = []
    result = unittest.TextTestRunner(resultclass=Outcomes).run(suite)
    if (not result.wasSuccessful() or result.skipped or result.expectedFailures
            or result.testsRun != len(originals) or sorted(passed) != sorted(originals)):
        raise ValueError("GIS reference did not pass every requested test exactly once")


GEOIP_FILES = (
    "GeoLite2-City-Test.mmdb", "GeoLite2-Country-Test.mmdb", "GeoLite2-ASN-Test.mmdb",
    "GeoIP2-City-Test.mmdb", "GeoIP2-Country-Test.mmdb",
    "dbip-city-lite-test.mmdb", "dbip-country-lite-test.mmdb",
)


def reference(archive, originals=None):
    """Use only the test databases from the hash-verified source distribution."""
    lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    if originals is not None:
        import django

        if django.get_version() != package["version"]:
            raise ValueError("Django version differs from uv.lock")
    sdist = package["sdist"]
    with tempfile.TemporaryDirectory(prefix="briar-gis-") as directory:
        if not archive:
            archive = Path(directory) / "django.tar.gz"
            with urllib.request.urlopen(sdist["url"], timeout=45) as response:
                archive.write_bytes(response.read(sdist["size"] + 1))
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if f"sha256:{digest}" != sdist["hash"]:
            raise ValueError("Django archive differs from uv.lock")
        with tarfile.open(archive, "r:gz") as source:
            source.extractall(directory, filter="data")
        root = Path(directory) / ("django-" + package["version"])
        rasters = root / "tests/gis_tests/data/rasters"
        if (rasters / "raster.tif").read_bytes() != (GIS / "fixtures/raster.tif").read_bytes():
            raise ValueError("GeoTIFF differs from Django's test fixture")
        values = [float(s) for s in (rasters / "raster.numpy.txt").read_text().split()]
        if values != list((GIS / "fixtures/raster.u8").read_bytes()):
            raise ValueError("Raster samples differ from Django's expected output")
        check_vector_fixtures(rasters.parent, GIS / "fixtures")
        check_geoapp_fixture(root / "tests/gis_tests/geoapp/fixtures/initial.json.gz",
                             GIS / "fixtures/geoapp.json")
        for app in ("distapp", "relatedapp", "geogapp"):
            fixture = root / "tests/gis_tests" / app / "fixtures/initial.json"
            if fixture.read_bytes() != (GIS / "fixtures" / f"{app}.json").read_bytes():
                raise ValueError(f"{app} fixture differs from Django")
        datasets = {name: (rasters.parent / "geoip2" / name).read_bytes() for name in GEOIP_FILES}
        if originals is not None:
            run_originals(root, originals)
        return datasets


def verify_native(directory, entries, manifest):
    for mode in ports.PRIMARY:
        actual = ports.validate_report(directory / f"{mode}.json", entries, mode)
        if sorted(actual) != manifest:
            raise ValueError(f"Incomplete GIS {mode} suite")


def build_bridge(path, sanitize=False):
    native = path / "native"
    native.mkdir(exist_ok=True)
    flags = ["-fsanitize=address", "-fno-omit-frame-pointer"] if sanitize else []
    objects = []
    for source in sorted(GIS.glob("*.c")):
        target = native / (source.stem + ".o")
        subprocess.run([os.environ.get("BLOOD_CC", "clang-18"), "-Wall", "-Wextra", "-Werror",
                        "-fPIC", *flags, "-c", source, "-o", target], check=True)
        objects.append(target)
    subprocess.run(["ar", "rcs", native / "libbriargis.a", *objects], check=True)


def prepare(path, datasets):
    path.mkdir(parents=True, exist_ok=False)
    for source in [CORE, *sorted(GIS.glob("*.blood")), GIS / "package.lock"]:
        if (path / source.name).exists():
            raise ValueError(f"Duplicate GIS source: {source.name}")
        shutil.copyfile(source, path / source.name)
    shutil.copytree(GIS / "fixtures", path / "fixtures")
    for name in GEOIP_FILES:
        (path / "fixtures" / name).write_bytes(datasets[name])
    build_bridge(path)


def native(entries, manifest, reports, workspace, datasets):
    prepare(workspace, datasets)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1", "PROJ_NETWORK": "OFF"}
    for args in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *args], cwd=workspace, env=env, check=True)
    reports.mkdir(parents=True, exist_ok=True)
    for mode in ports.PRIMARY:
        if mode == "asan":
            build_bridge(workspace, sanitize=True)
        with (reports / f"{mode}.json").open("wb") as stream:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                                    cwd=workspace, env=env, stdout=stream, check=False)
        if result.returncode:
            try:
                report = json.loads((reports / f"{mode}.json").read_bytes())
            except ValueError:
                report = {}
            bad = [test for test in report.get("choices", []) if test["observation"]["stop"] != "Complete"]
            for test in bad[:3]:
                print(test["name"], test["observation"].get("detail", "")[:600], file=sys.stderr)
            result.check_returncode()
    verify_native(reports, entries, manifest)


def summary(digest, entries, originals, manifest):
    return {"source_sha256": digest, "methods": sorted(entries), "python_methods": originals,
            "python_passed": len(originals), "native_tests": manifest,
            "release_passed": len(manifest), "asan_passed": len(manifest)}


def audit():
    entries, originals, manifest = plan()
    report = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    if report != summary(source_hash(), entries, originals, manifest):
        raise ValueError("Stale GIS reports. Rerun compatibility/gis_ports.py")
    return {name: value[1:] for name, value in entries.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact pinned PyPI sdist")
    parser.add_argument("--reports", type=Path, help="Retain raw GIS native JSON in a dedicated directory")
    parser.add_argument("--prepare", type=Path, help="Assemble a new standalone Blood workspace and exit")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare, reference(args.archive))
        return
    os.environ["PROJ_NETWORK"] = "OFF"
    digest = source_hash()
    entries, originals, manifest = plan()
    datasets = reference(args.archive, originals)
    with tempfile.TemporaryDirectory(prefix="briar-gis-reports-") as directory:
        native(entries, manifest, args.reports or Path(directory), Path(directory) / 'source', datasets)
    if digest != source_hash():
        raise ValueError("GIS source changed during verification")
    result = summary(digest, entries, originals, manifest)
    EVIDENCE.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"GIS passed {len(originals)} Django executions and {len(manifest)} tests in each native mode, "
          f"covering {len(entries)} distinct methods.")


if __name__ == "__main__":
    main()
