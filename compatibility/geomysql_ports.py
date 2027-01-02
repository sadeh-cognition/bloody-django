"""Pair six spatial Django cases with the optional MySQL 8.0.28 Blood adapter."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import mysql80_ports as mysql
import platform_ports as platform

FIXTURES = {
    "distapp": "712c34ffab7610957295f06dd4e0581c521316f04054ce3895acf94130dfdb7e",
    "geogapp": "1701a66cff01798155bcfa5acb8957ea1390718098e7120742d3e51ec79acc3b",
}


def labels():
    return (
        "gis_tests.distapp.tests.DistanceFunctionsTests.test_distance_function_raw_result",
        "gis_tests.distapp.tests.DistanceFunctionsTests.test_distance_function_raw_result_d_lookup",
        "gis_tests.distapp.tests.DistanceTest.test_mysql_geodetic_distance_error",
        "gis_tests.geogapp.tests.GeographyFunctionTests.test_geodetic_area_raises_if_not_supported",
        "gis_tests.gis_migrations.test_operations.OperationTests.test_alter_field_nullable_with_spatial_index",
        "gis_tests.gis_migrations.test_operations.OperationTests.test_remove_geom_field_nullable_with_index",
    )


def plan():
    entries, summary = platform.identify("geomysql", set(labels()), [
        Path(__file__).resolve(), *mysql.dependencies(),
    ])
    if set(entries) != set(labels()):
        raise ValueError("Missing or unexpected spatial MySQL label")
    summary.update(server=mysql.VERSION, python_passed=len(entries), fixture_sha256=FIXTURES,
                   backend="django.contrib.gis.db.backends.mysql")
    return entries, summary


def audit():
    return platform.audit("geomysql", plan)


def validate_reference(rows, reasons):
    actual = [(r["runtime_name"], r["defining_method"], r["python"]) for r in rows]
    if sorted(actual) != sorted((name, name, "passed") for name in labels()) or reasons != []:
        raise ValueError("Expected one original pass per spatial MySQL case and no skips")


def run_originals(base, env, source, reports):
    settings = mysql._SETTINGS + """
for database in DATABASES.values():
    database["ENGINE"] = "django.contrib.gis.db.backends.mysql"
GDAL_LIBRARY_PATH = os.environ.get("GDAL_LIBRARY_PATH")
GEOS_LIBRARY_PATH = os.environ.get("GEOS_LIBRARY_PATH")
"""
    (base / "mysql_geo_settings.py").write_text(settings, encoding="utf-8")
    path = (base, source, platform.ROOT / "compatibility", platform.ROOT / "scripts", env["PYTHONPATH"])
    child = dict(env, PYTHONPATH=os.pathsep.join(map(str, path)), PROJ_NETWORK="OFF", OPENBLAS_NUM_THREADS="1",
                 BRIAR_REASONS=str(reports / "reasons.json"), BRIAR_RUNTIME_CSV=str(reports / "django.csv"))
    # A private Linux GDAL/GEOS sysroot may be used in place of system libs.
    for key in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH", "GDAL_DATA", "PROJ_DATA"):
        if key in os.environ:
            child[key] = os.environ[key]
    if os.environ.get("LD_LIBRARY_PATH"):
        child["LD_LIBRARY_PATH"] += os.pathsep + os.environ["LD_LIBRARY_PATH"]
    with (reports / "replay.log").open("xb") as log:
        subprocess.run(
            [sys.executable, "-B", "runtests.py", "--parallel=1", "--verbosity=2",
             "--settings=mysql_geo_settings", *labels()],
            env=child, cwd=source / "tests", stdout=log, stderr=subprocess.STDOUT, check=True, timeout=300)
    with (reports / "django.csv").open(newline="", encoding="utf-8") as file:
        validate_reference(csv.DictReader(file), json.loads((reports / "reasons.json").read_bytes()))


def stage_fixtures(source, native):
    folder = native / "fixtures"
    folder.mkdir(exist_ok=True)
    for name, digest in FIXTURES.items():
        data = (source / "tests/gis_tests" / name / "fixtures/initial.json").read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Incorrect spatial fixture for {name}")
        with (folder / (name + ".json")).open("xb") as stream:
            stream.write(data)


def run(archive, packages, work, reports):
    _, expected = plan()
    if os.getuid() == 0 or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use an ordinary user and the locked CPython 3.12 environment")
    source = mysql.client.django_source(archive, work)
    if source.name != "django-5.2.20":
        raise ValueError("Expected Django 5.2.20")
    usr = mysql.prepare_server(packages, work)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MYSQL_", "MARIADB_"))}
    env["BLOOD_NO_VERDICT_CACHE"] = "1"
    native = mysql.prepare_native("geomysql", work, usr, env)
    stage_fixtures(source, native)
    reports.mkdir(parents=True, exist_ok=False)
    with mysql._server(usr) as (base, private, probe):
        (reports / "probe.json").write_text(json.dumps(probe, sort_keys=True, indent=2) + "\n")
        run_originals(base, private, source, reports)
        env.update({key: private[key] for key in ("BRIAR_SOCKET_PATH", "BRIAR_SOCKET_USER", "LD_LIBRARY_PATH")})
        for mode in platform.ports.PRIMARY:
            with (reports / (mode + ".json")).open("xb") as stream:
                subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                               cwd=native, env=env, stdout=stream, check=True, timeout=600)
    platform.finish(plan, "geomysql", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-geomysql-", dir="/tmp") as directory:
        work = Path(directory)
        run(args.archive, args.packages, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
