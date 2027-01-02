"""Use the same pinned SQLite library for the original Django cases and Blood."""
import argparse
import csv
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

import platform_ports as platform

DRIVER = platform.ROOT / "scripts/sqlite_334.py"
MANIFEST = platform.ROOT / "oldsqlite/manifest/package.blood"


def labels():
    return (
        "db_functions.json.test_json_array.JSONArrayNotSupportedTests.test_not_supported",
        "db_functions.json.test_json_object.JSONObjectNotSupportedTests.test_not_supported",
        "field_defaults.tests.DefaultTests.test_case_when_db_default_no_returning",
        "field_defaults.tests.DefaultTests.test_field_db_defaults_refresh",
    )


def plan():
    if sorted(runpy.run_path(str(DRIVER))["CASES"]) != sorted(labels()):
        raise ValueError("Unexpected SQLite 3.34 reference cases")
    entries, summary = platform.identify("oldsqlite", set(labels()), [
        Path(__file__).resolve(), DRIVER, MANIFEST,
    ])
    if set(entries) != set(labels()):
        raise ValueError("Missing SQLite 3.34 port")
    summary.update(python_passed=len(entries), sqlite="3.34.1", json1=False, returning=False)
    return entries, summary


def audit():
    return platform.audit("oldsqlite", plan)


def validate_reference(rows):
    actual = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in rows)
    if actual != sorted((name, name, "passed") for name in labels()):
        raise ValueError("Expected one original pass per SQLite 3.34 case")


def run(archive, sqlite_archive, work, reports):
    _, expected = plan()
    reference = work / "originals"
    libs = runpy.run_path(str(DRIVER))["run"](archive, reference, sqlite_archive)
    with (reference / "results.csv").open(newline="", encoding="utf-8") as stream:
        validate_reference(csv.DictReader(stream))
    reports.mkdir(parents=True, exist_ok=False)
    for name in ("results.csv", "probe.json", "replay.log"):
        shutil.copyfile(reference / name, reports / name)
    native = platform.prepare("oldsqlite", work)
    shutil.copyfile(MANIFEST, native / "package.blood")
    shutil.copyfile(libs / "libsqlite3.so.0", native / "native/libbriar_oldsqlite.so")
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1", LD_LIBRARY_PATH=str(libs))
    platform.check(native, env)
    for mode in platform.ports.PRIMARY:
        with (reports / (mode + ".json")).open("wb") as stream:
            subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                           cwd=native, env=env, stdout=stream, check=True)
    platform.finish(plan, "oldsqlite", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--sqlite-archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-sqlite-334-") as tmp:
        work = Path(tmp)
        run(args.archive, args.sqlite_archive, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
