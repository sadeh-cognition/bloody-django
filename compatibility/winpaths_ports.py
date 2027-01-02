"""Run native Windows-path tests and validate a separate Windows CPython replay."""
import argparse
from pathlib import Path
import os
import runpy
import subprocess
import tempfile

import platform_ports as platform

DRIVER = platform.ROOT / "scripts/windows_paths.py"
REFERENCE = platform.ROOT / "winpaths/reference"


def labels():
    return ("template_tests.test_loaders.FileSystemLoaderTests.test_case_sensitivity",)


def plan():
    driver = runpy.run_path(str(DRIVER))
    if tuple(driver["CASES"]) != labels():
        raise ValueError("Unexpected Windows replay selection")
    driver["validate"](REFERENCE)
    entries, summary = platform.identify("winpaths", set(labels()), [
        Path(__file__).resolve(), DRIVER,
        *(REFERENCE / name for name in ("probe.json", "results.csv", "reasons.json", "replay.log")),
    ])
    if set(entries) != set(labels()):
        raise ValueError("Windows comparison requires a matching native test")
    summary.update(python_passed=len(entries), reference="Windows CPython recorded separately",
                   native="Linux lexical Windows paths")
    return entries, summary


def audit():
    return platform.audit("winpaths", plan)


def run(work, reports):
    _, expected = plan()
    native = platform.prepare("winpaths", work)
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1")
    platform.check(native, env)
    reports.mkdir(parents=True, exist_ok=False)
    for mode in platform.ports.PRIMARY:
        with (reports / (mode + ".json")).open("wb") as stream:
            subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                           cwd=native, env=env, stdout=stream, check=True)
    platform.finish(plan, "winpaths", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-winpaths-") as tmp:
        work = Path(tmp)
        run(work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
