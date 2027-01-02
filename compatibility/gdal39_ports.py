"""Reproduce the two GDAL 3.9+ access-denial cases offline with GDAL 3.10.3."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from zipfile import ZipFile

import mariadb_ports
import platform_ports as platform

OVERLAY = platform.ROOT / "gdal39"
WHEEL = "pyogrio-0.11.1-cp312-cp312-manylinux_2_28_x86_64.whl"
URL = "https://files.pythonhosted.org/packages/e6/0f/8193a4a879f1284d693793e59a2e185c8fd3c47cb562b0e5daf7289997ea/" + WHEEL
SIZE = 27659721
WHEEL_SHA256 = "ab3aa6dbf2441d2407ce052233f2966324a3cff752bd43d99e4c779ea54e0a16"
LIBRARY = "libgdal-5661a9de.so.36.3.10.3"
LIBRARY_SHA256 = "8264b56e02a9841ce1500a4d3e7a2fbbd3ccf70b05b9c49eb5b801bee0a79685"
PRJ_SHA256 = "98aaf3d1c0ecadf1a424a4536de261c3daf4e373697cb86c40c43b989daf52eb"


def labels():
    return ["gis_tests.gdal_tests.test_srs.SpatialRefTest.test_no_" + kind + "_access"
            for kind in ("file", "network")]


def plan():
    entries, summary = platform.identify("gdal39", set(labels()), [
        Path(__file__).resolve(), Path(mariadb_ports.__file__).resolve(), OVERLAY / "manifest/package.blood",
        OVERLAY / "srs.c", OVERLAY / "offline.py", OVERLAY / "reference.py",
    ])
    if set(entries) != set(labels()):
        raise ValueError("GDAL access coverage differs from the two required originals")
    summary.update(python_passed=len(labels()), gdal="3.10.3", wheel=WHEEL, wheel_sha256=WHEEL_SHA256,
                   library_sha256=LIBRARY_SHA256, fixture_sha256=PRJ_SHA256)
    return entries, summary


def audit():
    return platform.audit("gdal39", plan)


def stage_library(wheel, work):
    # No wheel installation, imports or general extraction. Read the verified
    # bytes once, copy only the system ABI library and matching coordinate DB.
    if wheel is None:
        wheel = work / WHEEL
        with urllib.request.urlopen(URL, timeout=90) as response:
            wheel.write_bytes(response.read(SIZE + 1))
    with wheel.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size != SIZE or hashlib.file_digest(stream, "sha256").hexdigest() != WHEEL_SHA256:
            raise ValueError("Incorrect GDAL wheel digest or size")
        stream.seek(0)
        with ZipFile(stream) as archive:
            library = archive.read("pyogrio.libs/" + LIBRARY)
            if hashlib.sha256(library).hexdigest() != LIBRARY_SHA256:
                raise ValueError("Incorrect GDAL library digest")
            database = archive.read("pyogrio/proj_data/proj.db")
    lib = work / "lib"
    lib.mkdir()
    (lib / LIBRARY).write_bytes(library)
    (lib / "proj.db").write_bytes(database)
    return lib / LIBRARY


def prepare(native, library, work, env):
    shutil.copyfile(OVERLAY / "manifest/package.blood", native / "package.blood")
    libs = native / "native"
    # The linker uses libgdal39.so. The SONAME inside it points to the pinned
    # long name in the private rpath, not to the system libgdal.
    shutil.copyfile(library, libs / "libgdal39.so")
    obj = work / "srs.o"
    subprocess.run(["clang-18", "-std=c17", "-Wall", "-Wextra", "-Werror", "-fPIC", "-O2",
                    "-c", OVERLAY / "srs.c", "-o", obj], check=True)
    subprocess.run(["ar", "rcs", libs / "libbriar_gdal39.a", obj], check=True)
    if any(ch in str(library.parent) for ch in ",:\n"):
        raise ValueError("Unsupported library path")
    compiler = work / "private-cc"
    compiler.write_text(
        '#!/bin/bash\nfor arg in "$@"; do case "$arg" in -c|-v|--version|-E) '
        'exec /usr/bin/clang-18 "$@";; esac; done\n'
        'exec /usr/bin/clang-18 "$@" -Wl,--disable-new-dtags,-rpath,' + shlex.quote(str(library.parent)) + '\n',
        encoding="utf-8")
    compiler.chmod(0o700)
    env["BLOOD_CC"] = str(compiler)


def verify_django(path):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.reader(stream))
    required = [["runtime_name", "defining_method", "python"], *[[n, n, "passed"] for n in labels()]]
    if rows != required:
        raise ValueError("Missing or incorrect GDAL reference results")


def run(archive, wheel, work, reports):
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        raise RuntimeError("The pinned GDAL wheel and offline profile require Linux x86_64")
    _, expected = plan()
    source = mariadb_ports.django_source(archive, work)
    library = stage_library(wheel, work)
    reports.mkdir(parents=True, exist_ok=False)
    native = platform.prepare("gdal39", work)
    fixture = (source / "tests/gis_tests/data/cities/cities.prj").read_bytes()
    if hashlib.sha256(fixture).hexdigest() != PRJ_SHA256:
        raise ValueError("Incorrect cities.prj fixture")
    destination = native / "fixtures/cities/cities.prj"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(fixture)
    env = dict(os.environ, GDAL_LIBRARY_PATH=str(library), GDAL_DRIVER_PATH="disable",
               PROJ_DATA=str(library.parent), PROJ_NETWORK="OFF", BLOOD_NO_VERDICT_CACHE="1",
               BRIAR_RUNTIME_CSV=str(reports / "django.csv"))
    # Install the same mandatory kernel policy before either test program.
    isolated = [sys.executable, "-I", "-B", OVERLAY / "offline.py"]
    subprocess.run([*isolated, sys.executable, "-I", "-B", OVERLAY / "reference.py",
                    source, *labels()], cwd=work, env=env, stdin=subprocess.DEVNULL, check=True)
    verify_django(reports / "django.csv")
    prepare(native, library, work, env)
    platform.check(native, env)
    for mode in platform.ports.PRIMARY:
        with (reports / (mode + ".json")).open("xb") as stream:
            subprocess.run([*isolated, "blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                           cwd=native, env=env, stdin=subprocess.DEVNULL, stdout=stream, check=True)
    verify_django(reports / "django.csv")
    platform.finish(plan, "gdal39", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact locked Django sdist")
    parser.add_argument("--wheel", type=Path, help="Local copy of the pinned " + WHEEL)
    parser.add_argument("--reports", type=Path, help="New directory for django.csv, asan.json and release.json")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-gdal39-") as tmp:
        work = Path(tmp)
        run(args.archive, args.wheel, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
