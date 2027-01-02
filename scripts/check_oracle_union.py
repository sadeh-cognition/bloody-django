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


TARGET = [[-95.363151, 29.763374], [-96.467222, 32.751389]]
TOLERANCE = 0.00001
PROBE = adapter.OVERLAY / "probes/union_tests.blood"


def vertex_distances(vertices):
    """Use ordered two-dimensional pairs, including the radial boundary."""
    if (not isinstance(vertices, list) or len(vertices) != 2 or
            any(not isinstance(point, list) or len(point) != 2 or
                any(type(x) not in (int, float) or not math.isfinite(x) for x in point)
                for point in vertices)):
        raise ValueError("Malformed union vertices")
    return [math.dist(got, target) for got, target in zip(vertices, TARGET)]


def first_failure(vertices):
    """Locate the first false assertion in the current, unmodified Blood probe."""
    lines = [text.strip() for text in PROBE.read_text(encoding="utf-8").splitlines()]
    cursor = lines.index("std.sys.Stdio.eprintln(observed)")
    if lines.count("let tolerance = 0.00001") != 1:
        raise ValueError("Review native union tolerance")
    for i, distance in enumerate(vertex_distances(vertices)):
        x, y = vertices[i]
        want_x, want_y = TARGET[i]
        checks = (
            (f"assert (x{i} + {-want_x}).abs() <= 0.00001 && (y{i} - {want_y}).abs() <= 0.00001",
             max(abs(x - want_x), abs(y - want_y))),
            (f"assert matching_vertex(x{i},y{i},{want_x},{want_y},tolerance)", distance),
        )
        for guard, delta in checks:
            cursor += 1
            if lines[cursor:cursor + 1] != [guard]:
                raise ValueError("Review native union assertion order")
            if delta > TOLERANCE:
                return cursor + 1
    return None


def native_vertices(data, mode, failed, output):
    """Validate a whole uncached run, including failed observations."""
    expected = {"release": ("release", True, "none"), "asan": ("native", False, "asan")}
    engine, release, sanitizer = expected[mode]
    if (data["requested_engine"] != engine or data["release"] is not release or
            data["sanitizer"] != sanitizer or data["scope"] != "Reaching" or
            data["ok"] is not (not failed) or data["exit_code"] != int(failed) or
            data["head"] != data["evaluated"] or data["listing"] or data["exclusions"] or data["refusals"]):
        raise ValueError(f"Incorrect probe build or exit status in {mode}")
    if (data["picked"] != 1 or data["executed"] != 1 or data["failed"] != int(failed) or
            data["passed"] != 1 - int(failed) or len(data["choices"]) != 1 or
            any(data[k] for k in ("cached", "refused", "skipped", "omitted"))):
        raise ValueError(f"Unexpected probe totals in {mode}")
    case = data["choices"][0]
    obs = case["observation"]
    if (case["name"] != "briar.oracle " + CASE or case["engine"] != engine or obs["engine"] != engine or
            case["path"] != PROBE.name or case["reason"] != "Direct" or case["refusal"] or
            case["cached"] or obs["ran"] != 1 or obs["budget_reached"] or
            obs["stop"] != ("Failed" if failed else "Complete")):
        raise ValueError(f"Missing Oracle union probe in {mode}")
    # The Blood probe always writes the file before its coordinate assertions.
    # A failure also includes the same line in the captured diagnostic.
    lines = output.read_text(encoding="utf-8").splitlines() if output.is_file() else []
    if len(lines) != 1 or not lines[0].startswith("vertices ") or len(lines[0].split()) != 5:
        raise ValueError(f"Missing native union vertices in {mode}")
    coords = list(map(float, lines[0].split()[1:]))
    vertices = [coords[:2], coords[2:]]
    line = first_failure(vertices)
    if failed != (line is not None):
        raise ValueError(f"Native {mode} outcome contradicts the measured vertices")
    detail = obs["detail"].splitlines()
    if failed:
        failure = f"blood failure: assert failed in briar:briar.oracle {CASE} ({PROBE.name}:{line})"
        if detail[:2] != [lines[0], failure] or any(
                text.startswith(("vertices ", "blood failure:", "blood trap:")) for text in detail[2:]):
            raise ValueError(f"Unrelated or conflicting native failure in {mode}")
    elif detail and detail != lines:
        raise ValueError(f"Unexpected diagnostic in successful {mode} probe")
    return vertices


def check_reference(results, failed):
    """Keep an assertion mismatch separate from a database or runner error."""
    log = (results / "reference.log").read_text(encoding="utf-8").splitlines()
    with (results / "reference.csv").open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != ["runtime_name", "defining_method", "python"]:
            raise ValueError("Unexpected Django result columns")
        rows = list(reader)
    if not failed:
        adapter.validate_reference(rows, [CASE])
        return
    method = CASE.rsplit(".", 1)[-1]
    expected = f"FAIL: {method} ({CASE.rsplit('.', 1)[0]})"
    if (rows or [line for line in log if line.startswith(("FAIL:", "ERROR:"))] != [expected]
            or log.count("FAILED (failures=1)") != 1
            or log.count("AssertionError: False is not True") != 1
            or not any(line.endswith(f'/tests/gis_tests/geoapp/tests.py", line 907, in {method}') for line in log)):
        raise ValueError("Unexpected Django union failure")


def measured_summary(results, profile, version, failed):
    """Report observed agreement separately from Django's asserted result."""
    if not (results / "reference.json").is_file():
        raise SystemExit(f"Django did not reach the union assertion. Inspect {results / 'reference.log'}")
    image, _, expected_version = adapter.service.PROFILES[profile]
    if version != expected_version or failed != [n for n in ("Django", *adapter.ports.PRIMARY) if n in failed]:
        raise ValueError("Unexpected server version or failure list")
    ref = json.loads((results / "reference.json").read_bytes())
    distances = {"Django": vertex_distances(ref["actual"])}
    if (ref["method"] != CASE or ref["test_line"] != 908 or ref["expected"] != TARGET
            or ref["tolerance"] != TOLERANCE or ref["equals_exact"] is not ("Django" not in failed)
            or ref["equals_exact"] is not (max(distances["Django"]) <= TOLERANCE)):
        raise ValueError("Unexpected Django union assertion")
    check_reference(results, "Django" in failed)
    measured = {}
    for mode in adapter.ports.PRIMARY:
        data = json.loads((results / (mode + ".json")).read_bytes())
        measured[mode] = native_vertices(data, mode, mode in failed, results / (mode + "-vertices.txt"))
        distances[mode] = vertex_distances(measured[mode])
    same = {mode: vertices == ref["actual"] for mode, vertices in measured.items()}
    passed = {name: max(values) <= TOLERANCE for name, values in distances.items()}
    return dict(matches_observed_django_vertices=same, image=image, server=version,
                reference=ref, native_vertices=measured, ordered_vertex_distances=distances,
                meets_django_assertion=passed, failed=failed, parity_credit=0)


def summarize(results, profile, version, failed):
    summary = measured_summary(results, profile, version, failed)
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
        if original.returncode not in (0, 1):
            raise RuntimeError(f"Unexpected reference process exit {original.returncode}")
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
            if test.returncode not in (0, 1):
                raise RuntimeError(f"Unexpected native process exit {test.returncode}")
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
