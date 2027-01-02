"""Replay the outstanding Texas union on both sides without writing parity evidence."""
import argparse
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import oracle_ports as adapter

CASE = "gis_tests.geoapp.tests.GeoQuerySetTest.test_unionagg_tolerance"


def run(archive, work, results):
    results.mkdir(parents=True, exist_ok=False)
    source = adapter.mariadb_ports.django_source(archive, work)
    native = work / "native"
    native.mkdir()
    for path in [*adapter.inputs(), adapter.OVERLAY / "probes/union_tests.blood"]:
        shutil.copyfile(path, native / path.name)
    service = adapter.service
    failed = []
    with service.database() as (container, dsn, _):
        service.enable_extended(container)
        runtime = adapter.client.client_env(container, work)
        if os.environ.get("LD_LIBRARY_PATH"):
            runtime["LD_LIBRARY_PATH"] += ":" + os.environ["LD_LIBRARY_PATH"]
        env = dict(os.environ, **runtime, BLOOD_NO_VERDICT_CACHE="1", BRIAR_ORACLE_DSN=dsn)
        owner = service.create_user(container, "BRIARPREFLIGHT")
        adapter.fixture.populate(source, {**env, **owner}, check_roundtrip=True)
        reference = results / "reference.csv"
        reference.write_text("runtime_name,defining_method,python\n", encoding="utf-8")
        user = service.create_user(container, "BRIARREFUNION")
        with (results / "reference.log").open("xb") as log:
            original = subprocess.run(
                ["uv", "run", "--no-project", "--python", "3.10", "--with", "Django==5.2.20",
                 "--with", "cx_Oracle==8.3.0", "--with", "Pillow==12.2.0", "python",
                 "-I", "-B", adapter.OVERLAY / "reference.py", source, CASE],
                env={**env, **user, "BRIAR_ORACLE_LEGACY": "1", "BRIAR_RUNTIME_CSV": str(reference)},
                cwd=source / "tests", stdout=log, stderr=subprocess.STDOUT, timeout=600)
        if original.returncode:
            failed.append("Django")
        else:
            with reference.open(newline="", encoding="utf-8") as file:
                adapter.validate_reference(csv.DictReader(file), [CASE])
        name = "briar.oracle " + CASE
        for mode in adapter.ports.PRIMARY:
            user = service.create_user(container, "BRIAR" + mode.upper())
            test_env = {**env, **user}
            adapter.fixture.populate(source, test_env)
            adapter.build.build(native, Path(runtime["ORACLE_HOME"]), asan=mode == "asan")
            with (results / (mode + ".json")).open("xb") as log:
                test = subprocess.run(["blood", "test", name, "--frozen", "--engine", "native",
                                       "--" + mode, "--json"], cwd=native, env=test_env,
                                      stdout=log, timeout=600)
            if test.returncode:
                failed.append(mode)
    if failed:
        raise SystemExit(f"Unresolved union tolerance in {', '.join(failed)}. Inspect {results}")
    adapter.opt.verify_native(results, [name])
    print("Both implementations passed this probe. Independent review still required.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-oracle-union-") as work:
        run(args.archive, Path(work), args.reports.resolve())
