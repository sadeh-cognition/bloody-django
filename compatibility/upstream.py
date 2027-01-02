"""Run selected tests against Django itself, using the source archive pinned in uv.lock."""

import argparse
import hashlib
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from pathlib import Path

import django

ROOT = Path(__file__).resolve().parent
SAMPLE = (
    "urlpatterns",
    "template_tests.filter_tests.test_escape",
    "httpwrappers",
    "forms_tests.field_tests.test_integerfield",
    "basic",
    "transactions",
    "migrations.test_operations",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-inventory", type=Path, help="Full PostgreSQL inventory inside postgres/test_pg.py")
    parser.add_argument("--postgres-queries", action="store_true", help="Run the PostgreSQL query references inside postgres/test_pg.py")
    parser.add_argument("--psycopg2", action="store_true", help="Run the separate legacy PostgreSQL driver cases")
    parser.add_argument("--runtime-inventory", type=Path, help="Record every original case in a full SQLite test run")
    parser.add_argument("--ports", action="store_true", help="Audit and run the original tests linked to native ports")
    parser.add_argument("--inventory", type=Path, help="Index Python test definitions in a CSV and exit")
    parser.add_argument("--archive", type=Path, help="Local copy of the exact pinned PyPI sdist")
    parser.add_argument(
        "--full", action="store_true", help="Run all tests available with these dependencies"
    )
    parser.add_argument("labels", nargs="*", help="Django test labels instead of the default sample")
    options = parser.parse_args()
    if options.psycopg2 and not options.postgres_queries:
        parser.error("--psycopg2 requires --postgres-queries")
    if options.postgres_inventory and options.runtime_inventory:
        parser.error("Choose one database for the inventory")
    if (options.runtime_inventory or options.postgres_inventory) and (options.ports or options.labels or options.full or options.inventory or options.postgres_queries):
        parser.error("--runtime-inventory runs the full SQLite suite")
    if options.postgres_queries and (options.ports or options.labels or options.full or options.inventory):
        parser.error("--postgres-queries is a separate upstream test mode")
    if options.ports and (options.labels or options.full or options.inventory):
        parser.error("--ports is a separate upstream test mode")
    if options.inventory and (options.labels or options.full):
        parser.error("--inventory cannot be combined with a test run")
    if options.labels and options.full:
        parser.error("--full and explicit labels are mutually exclusive")
    metadata = tomllib.loads((ROOT / "uv.lock").read_text())
    package = next(p for p in metadata["package"] if p["name"] == "django")
    if django.get_version() != package["version"]:
        parser.error("Django version differs from uv.lock. Run with uv run --locked.")
    sdist = package["sdist"]
    with tempfile.TemporaryDirectory(prefix="briar-upstream-") as work:
        source = options.archive
        if not source:
            source = Path(work) / "django.tar.gz"
            with urllib.request.urlopen(sdist["url"], timeout=45) as response:
                source.write_bytes(response.read(sdist["size"] + 1))
        with source.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if f"sha256:{digest}" != sdist["hash"]:
            raise SystemExit("Django source digest differs from uv.lock")
        with tarfile.open(source, "r:gz") as archive:
            archive.extractall(work, filter="data")
        root = Path(work) / f"django-{package['version']}"
        if (root / "LICENSE").read_text() != (ROOT / "LICENSE.Django").read_text():
            raise SystemExit("Review the upstream license before continuing")
        if options.runtime_inventory or options.postgres_inventory:
            import os

            if options.postgres_inventory and not all(os.getenv(key) for key in ("BRIAR_REFERENCE_PORT", "BRIAR_REFERENCE_PASSWORD")):
                parser.error("Use postgres/test_pg.py --runtime-inventory with a disposable test instance")
            settings = "runtime_postgres" if options.postgres_inventory else "runtime_sqlite"
            destination = (options.runtime_inventory or options.postgres_inventory).resolve()
            if options.postgres_inventory and destination == (ROOT / "reports/django-runtime.csv").resolve():
                parser.error("Choose a separate output file for the PostgreSQL results")
            temporary = Path(work) / "runtime.csv"
            subprocess.run(
                [sys.executable, "tests/runtests.py", "--parallel", "4", "--settings", settings],
                cwd=root, env={**os.environ, "PYTHONPATH": str(ROOT), "BRIAR_RUNTIME_CSV": str(temporary)},
                check=True,
            )
            destination.write_bytes(temporary.read_bytes())
            return 0
        if options.postgres_queries:
            import os
            import re

            from importlib.metadata import version
            from importlib.util import find_spec
            from postgres_ports import check_originals, legacy_selection, selection, LEGACY_VERSION

            ports, selection_map = selection()
            if options.psycopg2:
                if find_spec("psycopg") is not None or version("psycopg2-binary") != LEGACY_VERSION:
                    parser.error("Use an isolated environment with only the pinned legacy driver")
                selection_map = legacy_selection(ports)
            elif find_spec("psycopg") is None:
                parser.error("Default PostgreSQL replay requires psycopg 3")
            names = sorted(selection_map)
            if not names or not os.environ.get("BRIAR_REFERENCE_PORT"):
                parser.error("Use postgres/test_pg.py --upstream with a disposable test instance")
            output = Path(os.environ.get("BRIAR_PG_ORIGINALS", str(Path(work) / "originals.csv"))).resolve()
            run = subprocess.run(
                [sys.executable, "tests/runtests.py", "--parallel", "1", "--settings", "runtime_postgres", *names],
                check=False, cwd=root, env={**os.environ, "PYTHONPATH": str(ROOT), "BRIAR_RUNTIME_CSV": str(output)},
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            print(run.stdout[-1800:])
            if (run.returncode or not re.search(rf"Ran {len(names)} tests? in ", run.stdout)
                    or not re.search(r"^OK$", run.stdout, re.MULTILINE)):
                raise SystemExit("PostgreSQL reference did not pass every requested test")
            check_originals(output, selection_map)
            print(f"Passed all {len(names)} original Django query tests on PostgreSQL")
            return 0
        if options.ports:
            from port_status import check_source

            check_source(root, package["version"])
            return 0
        if options.inventory:
            from inventory import write_inventory

            write_inventory(root, package["version"], options.inventory)
            return 0
        labels = [] if options.full else (options.labels or SAMPLE)
        print(
            f"Reference only: Django {package['version']} on SQLite. Blood is not tested here.", flush=True
        )
        return subprocess.run(
            [sys.executable, "tests/runtests.py", "--parallel", "1", *labels],
            cwd=root,
            check=False,
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
