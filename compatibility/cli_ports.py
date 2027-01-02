"""Pair command-line cases skipped on Python 3.12 with Python 3.11 and 3.14 runs."""
import argparse
import csv
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request

import port_status as ports

ROOT = ports.HOME.parent
sys.path.insert(0, str(ROOT / "scripts"))
import replay_skips

PYTHON = "3.14.2"
LEGACY_PYTHON = "3.11.14"
LEGACY = "test_runner.tests.ManageCommandTests.test_durations_lt_py312"
ORACLEDB = "26.2.0"
REPORT = ports.FILES / "cli-ports.json"
HISTORY = ports.HOME / "audits" / "py314-42e6c3b.csv"
ORACLE = "dbshell.test_oracle.OracleDbshellTests."
COMMAND = "user_commands.tests.CommandTests."
FILES = {
    LEGACY: "runner_legacy_tests.blood",
    **{ORACLE + suffix: "oracle_client_tests.blood"
       for suffix in ("test_without_rlwrap", "test_with_rlwrap", "test_parameters")},
    **{COMMAND + suffix: "management_color_tests.blood"
       for suffix in ("test_color_disabled_with_django_colors_nocolor", "test_color_enabled_by_default",
                      "test_force_color_does_not_affect_argparse_color", "test_no_color_flag_disables_color")},
}


def original_cases():
    if hashlib.sha256(HISTORY.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != (
        "acb71218a6f98c2abd2c0b0b48202f85ee7175f47bae8c5a95ce3e4d135cd564"
    ):
        raise ValueError("Python 3.14 reference history changed")
    with HISTORY.open(newline="", encoding="utf-8") as f:
        baseline = {r["runtime_name"]: r["defining_method"] for r in csv.DictReader(f)
                    if r["defining_method"] in FILES and r["python"] == "passed"}
    baseline[LEGACY] = LEGACY
    if set(baseline.values()) != FILES.keys():
        raise ValueError("Missing historical CLI label")
    with (ports.FILES / "django-runtime.csv").open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["defining_method"] in FILES]
    if (len(rows) != len(baseline) or any(row["python"] != "skipped" for row in rows)
            or {r["runtime_name"]: r["defining_method"] for r in rows} != baseline):
        raise ValueError("Unexpected CLI inventory")
    return baseline


def summary(cases):
    digest = hashlib.sha256()
    for path in (Path(__file__), ROOT / "scripts/replay_skips.py", ROOT / "scripts/replay_settings.py",
                 ports.HOME / "uv.lock", ports.HOME / "runtime_sqlite.py", HISTORY):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return dict(reference_sha256=digest.hexdigest(), python_version=PYTHON, oracledb=ORACLEDB,
                legacy_python=LEGACY_PYTHON, legacy_methods=[LEGACY],
                python_passed=len(cases), cases=cases, oracle_scope="client arguments only")


def paired(index, rows):
    named = {}
    for name, (kind, filename, line) in index.items():
        if filename not in FILES.values():
            continue
        if kind != "related" or FILES.get(name) != filename:
            raise ValueError(f"Unpaired CLI method {filename}:{line} {name}")
        row = rows[name]
        if (row["status"] != "partial" or row["release"] != "pass" or row["asan"] != "pass"
                or row["native_file"] != filename or row["line"] != str(line)):
            raise ValueError(f"Missing native result or wrong source for {name}")
        named[name] = (filename, line)
    if named.keys() != FILES.keys():
        raise ValueError("Missing CLI port")
    return named


def audit():
    if json.loads(REPORT.read_bytes()) != summary(original_cases()):
        raise ValueError("Stale CLI evidence. Run compatibility/cli_ports.py")
    with (ports.FILES / "port-status.csv").open(newline="", encoding="utf-8") as f:
        return paired(ports.port_index(), {row["source_name"]: row for row in csv.DictReader(f)})


def run(archive, work, cases):
    lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    sdist = package["sdist"]
    if not archive:
        archive = work / "django.tar.gz"
        with urllib.request.urlopen(sdist["url"], timeout=45) as response:
            archive.write_bytes(response.read(sdist["size"] + 1))
    with archive.open("rb") as f:
        if "sha256:" + hashlib.file_digest(f, "sha256").hexdigest() != sdist["hash"]:
            raise ValueError("Django archive does not match uv.lock")
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r:gz") as source:
            source.extractall(work, filter="data")
    root = work / ("django-" + package["version"])
    # These are SimpleTestCases using the database client's argument builder.
    # No server, schema creation, database credentials or external shell.
    (work / "client_settings.py").write_text(
        "from replay_settings import *\n"
        "DATABASES = {**DATABASES, 'default': {'ENGINE': 'django.db.backends.oracle', 'NAME': 'unused_local_alias'}}\n",
        encoding="utf-8",
    )
    # The runner reads its feature flags at import time. Use the actual
    # interpreter that predates unittest's --durations option.
    environment = work / "python311"
    subprocess.run(["uv", "venv", "--python", LEGACY_PYTHON, str(environment)], check=True)
    legacy = str(environment / "bin/python")
    requirements = [p["name"] + "==" + p["version"] for p in lock["package"]
                    if p["name"] in ("asgiref", "sqlparse")]
    subprocess.run(["uv", "pip", "install", "--python", legacy, *requirements], check=True)
    if subprocess.check_output([legacy, "-c", "import platform; print(platform.python_version())"],
                               text=True).strip() != LEGACY_PYTHON:
        raise ValueError("Unexpected legacy Python version")
    for key, prefix, executable in (("colors", COMMAND, sys.executable), ("oracle", ORACLE, sys.executable),
                                    ("durations", LEGACY, legacy)):
        group = {k: v for k, v in cases.items() if v.startswith(prefix)}
        if not group:
            raise ValueError(f"No command-line cases for {key}")
        settings = "client_settings" if prefix == ORACLE else "replay_settings"
        data = work / (key + ".csv")
        reasons = work / (key + ".json")
        env = dict(HOME=str(work), PATH="/usr/bin:/bin", LANG="C.UTF-8",
                   PYTHONPATH=":".join(map(str, (work, root, ROOT / "scripts", ports.HOME))),
                   BRIAR_RUNTIME_CSV=str(data), BRIAR_REASONS=str(reasons))
        subprocess.run([executable, "-B", "runtests.py", "--parallel=1", "--verbosity=2",
                        "--settings=" + settings, *sorted(group)], env=env, cwd=root / "tests", check=True, timeout=180)
        with data.open(newline="", encoding="utf-8") as f:
            actual = replay_skips.reconcile(group, csv.DictReader(f), json.loads(reasons.read_bytes()))
        if any(outcome != "passed" for outcome, _ in actual.values()):
            raise ValueError(f"CLI replay has skips or failures in {settings}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if sys.version.split()[0] != PYTHON or version("oracledb") != ORACLEDB:
        raise ValueError(f"Use Python {PYTHON} and oracledb {ORACLEDB}")
    cases = original_cases()
    with tempfile.TemporaryDirectory(prefix="briar-cli-") as directory:
        run(args.archive, Path(directory), cases)
    REPORT.write_text(json.dumps(summary(cases), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Passed {len(cases)} original Django command-line cases")


if __name__ == "__main__":
    main()
