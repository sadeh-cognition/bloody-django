"""Replay a standalone public GIS consumer against a file-backed GeoDjango application."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import gis_ports as gis  # noqa: E402

PROJECT = ROOT / "examples/spatial"
RASTER = gis.GIS / "fixtures/raster.tif"
TESTS = {
    "places.spatial consumer separates the boundary and hole, rolls back a conflict and reopens the database",
    "places.spatial consumer rejects a line in a point field and checks reference systems",
}
STEPS = [
    ("initial", "seed"),
    ("reopen", "read"),
    ("wrong_field", "wrong"),
    ("after_wrong_field", "read"),
    ("duplicate", "conflict"),
    ("after_rollback", "read"),
    ("changed", "move"),
    ("after_commit", "read"),
    ("raster", "raster"),
]


def inputs():
    return [PROJECT / "workspace.blood", PROJECT / "package.lock", PROJECT / "sites.json",
            PROJECT / "reference.py", *sorted((PROJECT / "app").glob("*.blood"))]


def digest():
    value = hashlib.sha256(gis.source_hash().encode())
    for path in [*inputs(), Path(__file__).resolve()]:
        value.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        value.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return value.hexdigest()


def prepare(work):
    vendor = work / "vendor/briar"
    work.mkdir(parents=True, exist_ok=False)
    vendor.mkdir(parents=True)
    (work / "app").mkdir()
    for path in inputs():
        shutil.copyfile(path, work / path.relative_to(PROJECT))
    for path in [gis.CORE, *(p for p in gis.GIS.glob("*.blood") if not p.name.endswith("_tests.blood"))]:
        if (vendor / path.name).exists():
            raise ValueError(f"Duplicate GIS input {path.name}")
        shutil.copyfile(path, vendor / path.name)
    # Blood permits the toolchain pin only on the workspace root.
    package = vendor / "package.blood"
    text = package.read_text(encoding="utf-8")
    pin = '    toolchain: "0.0.26"\n'
    if text.count(pin) != 1 or pin not in (work / "workspace.blood").read_text(encoding="utf-8"):
        raise ValueError("GIS and spatial consumer toolchains must match")
    package.write_text(text.replace(pin, ""), encoding="utf-8")
    gis.build_bridge(vendor)
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=work, check=True)


def exercise(work, executable, profile, env):
    db = work / (profile + ".sqlite3")
    result = {}
    for step, command in STEPS:
        path = RASTER if command == "raster" else db
        # A fresh process and database connection for every step.
        out = subprocess.check_output([*executable, command, path, work / "sites.json"],
                                      cwd=work, env=env, timeout=90)
        result[step] = json.loads(out)
    if not db.is_file() or not db.stat().st_size:
        raise ValueError("Missing persisted spatial data")
    validate(result)
    return result


def validate(data):
    if set(data) != {name for name, _ in STEPS}:
        raise ValueError("Incomplete spatial workflow")
    original, changed = data["initial"], data["changed"]
    if any(data[key] != original for key in ("reopen", "after_wrong_field", "after_rollback")):
        raise ValueError("A failed write changed the persisted rows")
    if (data["wrong_field"] != [["rejected", "LineString in Point field"]]
            or data["duplicate"] != [["rejected", "duplicate primary key"]]):
        raise ValueError("Wrong rejection reason")
    if data["after_commit"] != changed or len(original) != 8 or len(changed) != 8:
        raise ValueError("Wrong snapshot size or committed update lost")
    if original[:3] != changed[:3] or original[3][:3] != changed[3][:3] or original[3][3] == changed[3][3]:
        raise ValueError("The update must change precisely one point")
    if original[4:] != [["within", "Anchor"], ["intersects", "Anchor", "Border"],
                        ["touches", "Border"], ["disjoint", "Cutout", "Delta"]]:
        raise ValueError("Wrong boundary or hole semantics")
    if changed[4:] != [["within", "Anchor", "Delta"], ["intersects", "Anchor", "Border", "Delta"],
                       ["touches", "Border"], ["disjoint", "Cutout"]]:
        raise ValueError("Spatial predicates did not reflect the update")
    if data["raster"] != [["GTiff", "163", "174", "3086", "1"], ["band", "28362", "80217"]]:
        raise ValueError("Unexpected GeoTIFF metadata or sample sum")


def run(archive, work, reports):
    before = digest()
    reports.mkdir(parents=True, exist_ok=False)
    gis.reference(archive)  # Verify the bundled GeoTIFF against the locked Django source.
    prepare(work)
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1", BRIAR_SPATIAL_FIXTURE=str(work / "sites.json"))
    source = exercise(work, [sys.executable, "-B", work / "reference.py"], "django", env)
    result = {"django": "5.2.20", "source_sha256": before, "reference": source, "native": {}}
    for mode in gis.ports.PRIMARY:
        print("Spatial consumer", mode, flush=True)
        if mode == "asan":
            gis.build_bridge(work / "vendor/briar", sanitize=True)
        path = reports / f"{mode}.json"
        with path.open("xb") as stream:
            subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                           cwd=work, env=env, stdout=stream, check=True)
        if gis.ports.validate_report(path, {}, mode) != TESTS:
            raise ValueError("Unexpected native spatial test manifest")
        app = work / ("places-" + mode)
        subprocess.run(["blood", "build", "--frozen", "places.main", "--" + mode, "-o", app],
                       cwd=work, env=env, check=True)
        actual = exercise(work, [app], mode, env)
        for step, _ in STEPS:
            if actual[step] != source[step]:
                raise ValueError(f"{mode} differed from GeoDjango at {step}")
        result["native"][mode] = {"tests": sorted(TESTS), "observations": actual}
    if digest() != before:
        raise ValueError("Spatial consumer inputs changed during replay")
    (reports / "spatial-project.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(f"{len(STEPS)} GeoDjango steps matched in each native mode, {len(TESTS)} Blood tests per mode")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact pinned Django source archive")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--reports", type=Path, help="New directory for fresh verification reports")
    output.add_argument("--prepare", type=Path, help="Create a standalone workspace without running comparisons")
    args = parser.parse_args()
    os.environ["PROJ_NETWORK"] = "OFF"
    if args.prepare:
        prepare(args.prepare.resolve())
        return
    with tempfile.TemporaryDirectory(prefix="briar-spatial-project-") as directory:
        run(args.archive, Path(directory) / "project", args.reports.resolve())


if __name__ == "__main__":
    main()
