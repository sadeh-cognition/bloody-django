"""Verify the standalone GIS utilities against the locked, unmodified Django tests."""

import argparse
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
    "gis_tests.gdal_tests.test_driver.DriverTest.",
    "gis_tests.gdal_tests.test_envelope.EnvelopeTest.",
    "gis_tests.test_measure.AreaTest.",
    "gis_tests.test_measure.DistanceTest.",
    LIST,
    "gis_tests.geos_tests.test_geos_limit.GEOSLimitTest.",
)


def source_hash():
    digest = hashlib.sha256()
    for path in [CORE, *sorted(GIS.glob("*.blood")), GIS / "drivers.c", GIS / "package.lock", Path(__file__),
                 ports.HOME / "port_status.py", ports.HOME / "uv.lock"]:
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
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
        if name.startswith(LIST):
            originals[name.replace(".ListMixinTest.", ".ListMixinTestSingle.")] = name
    return entries, originals, sorted("briar." + name for name in manifest)


def plan():
    return selection(ports.port_index(), {
        path: path.read_text(encoding="utf-8") for path in sorted(GIS.glob("*.blood"))
    })


def run_originals(root, originals):
    import django
    from django.conf import settings

    sys.path.insert(0, str(root / "tests"))
    libraries = {key: os.environ[key] for key in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH")
                 if key in os.environ}
    settings.configure(SECRET_KEY="gis-test-only", **libraries)
    django.setup()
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


def reference(archive, originals):
    import django

    lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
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
        run_originals(Path(directory) / ("django-" + package["version"]), originals)


def verify_native(directory, entries, manifest):
    for mode in ports.PRIMARY:
        actual = ports.validate_report(directory / f"{mode}.json", entries, mode)
        if sorted(actual) != manifest:
            raise ValueError(f"Incomplete GIS {mode} suite")


def build_bridge(path, sanitize=False):
    native = path / "native"
    native.mkdir(exist_ok=True)
    obj = native / "drivers.o"
    flags = ["-fsanitize=address", "-fno-omit-frame-pointer"] if sanitize else []
    subprocess.run([os.environ.get("BLOOD_CC", "clang-18"), "-Wall", "-Wextra", "-Werror",
                    "-fPIC", *flags, "-c", GIS / "drivers.c", "-o", obj], check=True)
    subprocess.run(["ar", "rcs", native / "libbriargis.a", obj], check=True)


def prepare(path):
    path.mkdir(parents=True, exist_ok=False)
    for source in [CORE, *sorted(GIS.glob("*.blood")), GIS / "package.lock"]:
        if (path / source.name).exists():
            raise ValueError(f"Duplicate GIS source: {source.name}")
        shutil.copyfile(source, path / source.name)
    build_bridge(path)


def native(entries, manifest, reports, workspace):
    prepare(workspace)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    for args in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *args], cwd=workspace, env=env, check=True)
    reports.mkdir(parents=True, exist_ok=True)
    for mode in ports.PRIMARY:
        if mode == "asan":
            build_bridge(workspace, sanitize=True)
        with (reports / f"{mode}.json").open("wb") as stream:
            subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                           cwd=workspace, env=env, stdout=stream, check=True)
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
        prepare(args.prepare)
        return
    digest = source_hash()
    entries, originals, manifest = plan()
    reference(args.archive, originals)
    with tempfile.TemporaryDirectory(prefix="briar-gis-reports-") as directory:
        native(entries, manifest, args.reports or Path(directory), Path(directory) / 'source')
    if digest != source_hash():
        raise ValueError("GIS source changed during verification")
    result = summary(digest, entries, originals, manifest)
    EVIDENCE.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"GIS passed {len(originals)} Django executions and {len(manifest)} tests in each native mode, "
          f"covering {len(entries)} distinct methods.")


if __name__ == "__main__":
    main()
