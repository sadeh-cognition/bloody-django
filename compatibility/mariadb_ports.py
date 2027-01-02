"""Run disposable local MariaDB comparisons using an unprivileged private sysroot."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request

import platform_ports as platform
import replay_skips

ROOT = platform.ROOT
OVERLAY = ROOT / "mariadb"
FIXTURE = OVERLAY / "reference"
HISTORY = {
    "labels": "cf00216d3b3ddcf84daf0138d09be5171cd9ac12e698abb3fe0c448d95c75a99",
    "passed": "18ad16ce7d5b03a5eb943a939e8e9defb69d689a56ee46da7929a7331e24b071",
}


def baseline():
    known = {}
    for key, digest in HISTORY.items():
        data = (FIXTURE / key).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Different MariaDB reference list {key}")
        labels = data.decode().splitlines()
        if len(set(labels)) != len(labels):
            raise ValueError("Duplicate MariaDB reference")
        known[key] = set(labels)
    if not known["passed"] <= known["labels"]:
        raise ValueError("Unknown MariaDB reference result")
    return known["labels"], known["passed"]


def plan():
    labels, passed = baseline()
    entries, summary = platform.identify("mariadb", passed, [
        Path(__file__).resolve(), OVERLAY / "manifest/package.blood", OVERLAY / "session.c",
        *(FIXTURE / f for f in ("labels", "passed", "run", "bootstrap.py", "prepare.py", "ubuntu-noble-amd64.lock")),
    ])
    summary.update(server="10.11.14-MariaDB", python_passed=len(passed), python_skipped=len(labels-passed),
                   reference_passes=sorted(passed), reference_skips=sorted(labels-passed))
    return entries, summary


def audit():
    return platform.audit("mariadb", plan)


def validate_reference(rows, reasons):
    labels, passed = baseline()
    actual = replay_skips.reconcile({n: n for n in labels}, rows, reasons)
    for name, (status, _) in actual.items():
        if status != ("passed" if name in passed else "skipped"):
            raise ValueError(f"Unexpected MariaDB outcome for {name}: {status}")


def django_source(archive, work):
    lock = tomllib.loads((ROOT / "compatibility/uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    spec = package["sdist"]
    if archive is None:
        archive = work / "django.tar.gz"
        with urllib.request.urlopen(spec["url"], timeout=60) as response:
            archive.write_bytes(response.read(spec["size"] + 1))
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != spec["hash"]:
            raise ValueError("Wrong Django archive")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as source:
            source.extractall(work, filter="data")
    return work / ("django-" + package["version"])


def prepare_client(work, usr, env):
    native = platform.prepare("mariadb", work)
    shutil.copyfile(OVERLAY / "manifest/package.blood", native / "package.blood")
    libs = native / "native"
    lib = usr / "lib/x86_64-linux-gnu"
    include = usr / "include"
    shutil.copyfile(lib / "libmysqlclient.so.21", libs / "libmysqlclient.so")
    obj = work / "session.o"
    subprocess.run(["clang-18", "-std=c17", "-Wall", "-Wextra", "-Werror", "-fPIC", "-O2",
                    "-I", include, "-I", include / "mysql", "-c", OVERLAY / "session.c", "-o", obj], check=True)
    subprocess.run(["ar", "rcs", libs / "libbriar_mariadb.a", obj], check=True)
    # Native cohorts may run without LD_LIBRARY_PATH. Keep the private
    # dynamic link path local to temporary test executables only.
    compiler = work / "private-cc"
    if any(c in str(lib) for c in ",:\n"):
        raise ValueError("Unsupported library path")
    compiler.write_text(
        '#!/bin/bash\nfor arg in "$@"; do case "$arg" in -c|-v|--version|-E) '
        'exec /usr/bin/clang-18 "$@";; esac; done\n'
        'exec /usr/bin/clang-18 "$@" -Wl,--disable-new-dtags,-rpath,' + shlex.quote(str(lib)) + '\n',
        encoding="utf-8")
    compiler.chmod(0o700)
    env["BLOOD_CC"] = str(compiler)
    platform.check(native, env)
    return native


def verify_server(folder):
    version, standalone, local_infile = (folder / "server.tsv").read_text().strip().split("\t")
    if not version.startswith("10.11.14-MariaDB-") or (standalone, local_infile) != ("1", "0"):
        raise ValueError("Unexpected server version or isolation settings")


def run(archive, packages, work, reports):
    _, expected = plan()
    if os.getuid() == 0 or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use an ordinary user and the locked CPython 3.12 environment")
    source = django_source(archive, work)
    sysroot = work / "sysroot"
    subprocess.run([sys.executable, "-B", FIXTURE / "prepare.py", sysroot, "--packages",
                    packages or work / "debs", *([] if packages else ["--download"])], check=True)
    env = {**os.environ, "BRIAR_MARIADB_SYSROOT": str(sysroot), "BRIAR_DJANGO_SOURCE": str(source),
           "BRIAR_COMPATIBILITY": str(ROOT / "compatibility"), "BRIAR_PYTHON": sys.executable,
           "BLOOD_NO_VERDICT_CACHE": "1", "BRIAR_TEST_MODES": "release asan"}
    env.pop("BRIAR_NATIVE", None)
    reports.mkdir(parents=True, exist_ok=True)
    reference = reports / "django"
    command = ["bash", FIXTURE / "run"]
    subprocess.run([*command, reference, FIXTURE / "labels"], env=env, check=True)
    verify_server(reference)
    with (reference / "runtime.csv").open(newline="", encoding="utf-8") as file:
        validate_reference(list(csv.DictReader(file)), json.loads((reference / "skip-reasons.json").read_bytes()))
    env["BRIAR_NATIVE"] = str(prepare_client(work, sysroot / "usr", env))
    native = reports / "blood"
    subprocess.run([*command, native, FIXTURE / "labels"], env=env, check=True)
    verify_server(native)
    platform.finish(plan, "mariadb", expected, native)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=Path, help="Local directory with all the locked .deb files")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-mariadb-") as directory:
        work = Path(directory).resolve()
        run(args.archive, args.packages, work, (args.reports or work / "reports").resolve())


if __name__ == "__main__":
    main()
