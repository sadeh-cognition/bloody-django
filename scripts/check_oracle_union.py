"""Replay the outstanding Texas union on both sides without writing parity evidence."""
import argparse
import csv
import json
import math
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


def native_vertices(data, mode, failed, output):
    """Validate a whole uncached run, including failed observations."""
    expected = {"release": ("release", True, "none"), "asan": ("native", False, "asan")}
    engine, release, sanitizer = expected[mode]
    if (data["requested_engine"] != engine or data["release"] is not release or
            data["sanitizer"] != sanitizer or data["scope"] != "Reaching" or
            data["ok"] is not (not failed) or data["exit_code"] != int(failed)):
        raise ValueError(f"Incorrect probe build or exit status in {mode}")
    if (data["picked"] != 1 or data["executed"] != 1 or data["failed"] != int(failed) or
            data["passed"] != 1 - int(failed) or len(data["choices"]) != 1 or
            any(data[k] for k in ("cached", "refused", "skipped", "omitted"))):
        raise ValueError(f"Unexpected probe totals in {mode}")
    case = data["choices"][0]
    obs = case["observation"]
    if (case["name"] != "briar.oracle " + CASE or case["engine"] != engine or obs["engine"] != engine or
            case["cached"] or obs["ran"] < 1 or
            obs["stop"] != ("Failed" if failed else "Complete")):
        raise ValueError(f"Missing Oracle union probe in {mode}")
    if failed and f"assert failed in briar:briar.oracle {CASE} (union_tests.blood:" not in obs["detail"]:
        raise ValueError(f"Unrelated native failure in {mode}")
    lines = output.read_text().splitlines() if output.exists() else obs["detail"].splitlines()
    entries = [line.split()[1:] for line in lines if line.startswith("vertices ")]
    if len(entries) != 1 or len(entries[0]) != 4:
        raise ValueError(f"Missing native union vertices in {mode}")
    coords = list(map(float, entries[0]))
    if not all(map(math.isfinite, coords)):
        raise ValueError(f"Non-finite native union result in {mode}")
    return [coords[:2], coords[2:]]


def summarize(results, profile, version, failed):
    """Preserve both the original assertion and any backend agreement."""
    if not (results / "reference.json").is_file():
        raise SystemExit(f"Django did not reach the union assertion. Inspect {results / 'reference.log'}")
    ref = json.loads((results / "reference.json").read_bytes())
    if (ref["method"] != CASE or ref["test_line"] != 908 or
            ref["expected"] != [[-95.363151, 29.763374], [-96.467222, 32.751389]] or
            ref["tolerance"] != 0.00001 or ref["equals_exact"] is not ("Django" not in failed)):
        raise ValueError("Unexpected Django union assertion")
    if (len(ref["actual"]) != 2 or any(len(point) != 2 or not all(map(math.isfinite, point))
                                       for point in ref["actual"])):
        raise ValueError("Unexpected Django union shape")
    measured = {}
    for mode in adapter.ports.PRIMARY:
        data = json.loads((results / (mode + ".json")).read_bytes())
        measured[mode] = native_vertices(data, mode, mode in failed, results / (mode + "-vertices.txt"))
    same = {mode: vertices == ref["actual"] for mode, vertices in measured.items()}
    summary = dict(matches_observed_django_vertices=same, image=adapter.service.PROFILES[profile][0], server=version,
                   reference=ref, native_vertices=measured, failed=failed, parity_credit=0)
    with (results / "union.json").open("x", encoding="utf-8") as file:
        json.dump(summary, file, indent=2)
        file.write("\n")


def run(archive, work, results, profile):
    results.mkdir(parents=True, exist_ok=False)
    source = adapter.mariadb_ports.django_source(archive, work)
    native = work / "native"
    native.mkdir()
    for path in [*adapter.inputs(), adapter.OVERLAY / "probes/union_tests.blood"]:
        shutil.copyfile(path, native / path.name)
    service = adapter.service
    failed = []
    with service.database(profile=profile) as (container, dsn, version):
        if profile == "xe":
            service.enable_extended(container)
        runtime = adapter.client.client_env(container, work)
        if os.environ.get("LD_LIBRARY_PATH"):
            runtime["LD_LIBRARY_PATH"] += ":" + os.environ["LD_LIBRARY_PATH"]
        env = dict(os.environ, **runtime, BLOOD_NO_VERDICT_CACHE="1", BRIAR_ORACLE_DSN=dsn,
                   BRIAR_ORACLE_PROFILE=profile)
        owner = service.create_user(container, "BRIARPREFLIGHT", profile=profile)
        adapter.fixture.populate(source, {**env, **owner}, check_roundtrip=True)
        reference = results / "reference.csv"
        reference.write_text("runtime_name,defining_method,python\n", encoding="utf-8")
        user = service.create_user(container, "BRIARREFUNION", profile=profile)
        with (results / "reference.log").open("xb") as log:
            original = subprocess.run(
                ["uv", "run", "--no-project", "--python", "3.10", "--with", "Django==5.2.20",
                 "--with", "cx_Oracle==8.3.0", "--with", "Pillow==12.2.0", "python",
                 "-I", "-B", ROOT / "scripts/observe_oracle_union.py", source, adapter.OVERLAY / "reference.py",
                 CASE, results / "reference.json"],
                env={**env, **user, "BRIAR_ORACLE_LEGACY": "1", "BRIAR_RUNTIME_CSV": str(reference)},
                cwd=source / "tests", stdout=log, stderr=subprocess.STDOUT, timeout=600)
        if original.returncode:
            failed.append("Django")
        else:
            with reference.open(newline="", encoding="utf-8") as file:
                adapter.validate_reference(csv.DictReader(file), [CASE])
        name = "briar.oracle " + CASE
        for mode in adapter.ports.PRIMARY:
            user = service.create_user(container, "BRIAR" + mode.upper(), profile=profile)
            test_env = {**env, **user}
            adapter.fixture.populate(source, test_env)
            adapter.build.build(native, Path(runtime["ORACLE_HOME"]), asan=mode == "asan")
            with (results / (mode + ".json")).open("xb") as log:
                test = subprocess.run(["blood", "test", name, "--frozen", "--engine", "native",
                                       "--" + mode, "--json"], cwd=native, env=test_env,
                                      stdout=log, timeout=600)
            vertices = native / "union-vertices.txt"
            if vertices.exists():
                shutil.move(vertices, results / (mode + "-vertices.txt"))
            if test.returncode:
                failed.append(mode)
    summarize(results, profile, version, failed)
    if failed:
        raise SystemExit(f"Unresolved union tolerance in {', '.join(failed)}. Inspect {results}")
    print("Both implementations passed this probe. Independent review still required.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["xe", "free"], default="xe")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-oracle-union-") as work:
        run(args.archive, Path(work), args.reports.resolve(), args.profile)
