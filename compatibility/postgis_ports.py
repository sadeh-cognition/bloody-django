"""Pair Django's PostGIS cases with native Blood in a disposable local database."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import csv
import gzip
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

import mariadb_ports
import platform_ports as platform

ROOT = platform.ROOT
OVERLAY = ROOT / "postgis"
IMAGE = "postgis/postgis@sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba"
EXPECTED = {"geo3d": 9, "geoapp": 9, "geogapp": 4, "gis_migrations": 8, "rasterapp": 21}
MANIFEST = [ROOT / "postgres" / name for name in ("package.blood", "package.lock")]


def labels():
    names = (OVERLAY / "labels").read_text(encoding="utf-8").splitlines()
    if (len(set(names)) != len(names) or not all(n.startswith("gis_tests.") for n in names)
            or Counter(n.split(".")[1] for n in names) != EXPECTED):
        raise ValueError("Invalid PostGIS reference selection")
    return names


def plan():
    entries, summary = platform.identify("postgis", set(labels()), [
        Path(__file__).resolve(), Path(mariadb_ports.__file__).resolve(), *MANIFEST,
        OVERLAY / "reference.py", OVERLAY / "labels", ROOT / "gis/fixtures/geoapp.json",
    ])
    if set(entries) != set(labels()):
        raise ValueError("Each selected PostGIS definition needs exactly one native test")
    summary.update(python_passed=len(entries), image=IMAGE, postgis="3.5.2", postgres="17")
    return entries, summary


def audit():
    return platform.audit("postgis", plan)


def validate_reference(rows):
    actual = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in rows)
    if actual != sorted((name, name, "passed") for name in labels()):
        raise ValueError("Missing or unexpected PostGIS outcomes")


def docker(*args, env=None, timeout=60):
    return subprocess.check_output(["docker", *args], env=env, text=True, timeout=timeout).strip()


@contextmanager
def database(reports):
    password = secrets.token_hex(24)
    if subprocess.run(["docker", "image", "inspect", IMAGE], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL, timeout=30).returncode:
        docker("pull", IMAGE, timeout=360)
    container = docker(
        "run", "--rm", "--detach", "--pull=never", "--publish", "127.0.0.1::5432",
        "--env", "POSTGRES_PASSWORD", "--tmpfs", "/var/lib/postgresql/data:rw,size=768m", IMAGE,
        env={**os.environ, "POSTGRES_PASSWORD": password},
    )
    try:
        for _ in range(90):
            probe = subprocess.run(["docker", "exec", container, "pg_isready", "-h", "127.0.0.1",
                                    "-U", "postgres"], stdout=subprocess.DEVNULL, timeout=15)
            if not probe.returncode:
                break
            time.sleep(1)
        else:
            raise TimeoutError("Disposable PostGIS server did not start")
        address = docker("port", container, "5432/tcp")
        host, _, port = address.partition(":")
        if host != "127.0.0.1" or not port.isdecimal():
            raise ValueError("Unexpected PostGIS listener")

        def command(db, sql):
            return docker("exec", container, "psql", "-U", "postgres", "-d", db,
                          "-v", "ON_ERROR_STOP=1", "-qAtc", sql)

        command("postgres", "CREATE DATABASE spatial_tpl")
        for db in ("postgres", "spatial_tpl"):
            command(db, "CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS postgis_raster")
            version = command(db, "SELECT current_setting('server_version_num'),postgis_lib_version(),postgis_raster_lib_version()")
            major, extension, raster = version.split("|")
            if major != "170005" or extension != "3.5.2" or raster != "3.5.2 dea6d0a":
                raise RuntimeError(f"Unexpected server version {version}")
        (reports / "version.txt").write_text(version + "\n", encoding="utf-8")
        yield port, password
    finally:
        docker("rm", "-f", container)


def prepare(work, source):
    native = work / "native"
    native.mkdir()
    for path in [*MANIFEST, *OVERLAY.glob("*.blood")]:
        shutil.copyfile(path, native / path.name)
    fixtures = native / "fixtures"
    fixtures.mkdir()
    tests = source / "tests/gis_tests"
    geoapp = ROOT / "gis/fixtures/geoapp.json"
    geography = OVERLAY / "fixtures/geo3_geogapp.json"
    if gzip.decompress((tests / "geoapp/fixtures/initial.json.gz").read_bytes()) != geoapp.read_bytes():
        raise ValueError("Unexpected geoapp fixture")
    if (tests / "geogapp/fixtures/initial.json").read_bytes() != geography.read_bytes():
        raise ValueError("Unexpected geogapp fixture")
    for path in (geoapp, geography):
        shutil.copyfile(path, fixtures / path.name)
    platform.check(native, dict(os.environ))
    return native


def originals(source, reports, port, password):
    groups = defaultdict(list)
    for name in labels():
        groups[".".join(name.split(".")[:2])].append(name)
    path = reports / "django.csv"
    path.write_text("runtime_name,defining_method,python\n", encoding="utf-8")
    env = dict(os.environ, BRIAR_REFERENCE_PORT=port, BRIAR_REFERENCE_PASSWORD=password,
               BRIAR_RUNTIME_CSV=str(path))
    with (reports / "replay.log").open("xb") as log:
        for app, cases in groups.items():
            subprocess.run([sys.executable, "-I", "-B", OVERLAY / "reference.py", source, app, *cases],
                           env=env, cwd=source / "tests", check=True, stdout=log,
                           stderr=subprocess.STDOUT, timeout=300)
    with path.open(newline="", encoding="utf-8") as file:
        validate_reference(csv.DictReader(file))


def run(archive, work, reports):
    _, expected = plan()
    source = mariadb_ports.django_source(archive, work)
    reports.mkdir(parents=True, exist_ok=False)
    native = prepare(work, source)
    with database(reports) as (port, password):
        originals(source, reports, port, password)
        url = f"postgres://postgres:{password}@127.0.0.1:{port}/postgres?sslmode=disable"
        env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1", BRIAR_PG_TEST_URL=url)
        for mode in platform.ports.PRIMARY:
            with (reports / (mode + ".json")).open("xb") as stream:
                subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                               env=env, cwd=native, stdout=stream, check=True)
    platform.finish(plan, "postgis", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-postgis-") as tmp:
        work = Path(tmp)
        run(args.archive, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
