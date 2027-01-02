"""Verify three skipped capability checks against stock Django 5.2 backends."""
import argparse
from contextlib import contextmanager, ExitStack
import csv
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile

import mariadb_ports as maria
import platform_ports as platform

KIND = "thirdparty"
OVERLAY = platform.ROOT / KIND
IMAGES = {
    "firebird": "firebirdsql/firebird@sha256:6c6fc22b01a8deef3922d7de865fe0181f90b138834d28ac27c57d7cdf92f7a7",
    "clickhouse": "clickhouse/clickhouse-server@sha256:0152dd511befe6a2c2ef53e930726179669b08116da78500b37c51c96ff5ee77",
}
VERSIONS = {"firebird": "3.0.15", "clickhouse": "25.8.33.6"}
DRIVERS = {"firebird": "5.0.4", "clickhouse": "2.0"}
CASES = {
    "firebird": [
        "prefetch_related.tests.PrefetchLimitTests.test_window_not_supported",
        "select_for_update.tests.SelectForUpdateTests.test_unsupported_nowait_raises_error",
    ],
    "clickhouse": [
        "backends.base.test_operations.DatabaseOperationTests.test_subtract_temporals",
    ],
}


def labels():
    return {name for cases in CASES.values() for name in cases}


def plan():
    entries, summary = platform.identify(KIND, labels(), [
        Path(__file__).resolve(), Path(maria.__file__).resolve(), OVERLAY / "reference.py",
        OVERLAY / "requirements.lock", OVERLAY / "manifest/package.blood", OVERLAY / "manifest/package.lock",
    ])
    if set(entries) != labels():
        raise ValueError("Missing or unexpected third-party methods")
    summary.update(images=IMAGES, servers=VERSIONS, drivers=DRIVERS, cases=CASES,
                   python_passed=len(entries), python_skipped=0)
    return entries, summary


def audit():
    return platform.audit(KIND, plan)


@contextmanager
def service(kind):
    password = "B" + secrets.token_hex(14)
    if kind == "firebird":
        port, var = 3050, "FIREBIRD_ROOT_PASSWORD"
        options = ["-e", "FIREBIRD_DATABASE=main.fdb", "-e", "FIREBIRD_DATABASE_DEFAULT_CHARSET=UTF8"]
        client = {"ISC_USER": "SYSDBA", "ISC_PASSWORD": password}
    else:
        port, var = 9000, "CLICKHOUSE_PASSWORD"
        options = ["--memory=2g", "--cpus=2", "--ulimit", "nofile=262144:262144"]
        client = {var: password}
    image = IMAGES[kind]
    if subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL, timeout=30).returncode:
        subprocess.run(["docker", "pull", image], check=True, timeout=1200)
    container = subprocess.check_output(
        ["docker", "run", "--rm", "-d", "-p", f"127.0.0.1::{port}", "-e", var, *options, image],
        env={**os.environ, var: password}, text=True, timeout=90,
    ).strip()
    if not re.fullmatch("[0-9a-f]{64}", container):
        raise RuntimeError("Invalid container ID")
    try:
        addr = subprocess.check_output(["docker", "port", container, f"{port}/tcp"],
                                       text=True, timeout=30).strip()
        match = re.fullmatch(r"127\.0\.0\.1:(\d+)", addr)
        if not match:
            raise RuntimeError("Unexpected published address")
        yield container, match[1], client
    finally:
        subprocess.run(["docker", "rm", "-f", container], check=True, timeout=90)


def python_env(work):
    venv = work / "venv"
    subprocess.run(["uv", "venv", "--python", "3.12", venv], check=True)
    python = venv / "bin/python"
    subprocess.run(["uv", "pip", "install", "--python", python, "--require-hashes", "--no-deps",
                    "--only-binary=:all:", "-r", OVERLAY / "requirements.lock"], check=True)
    return python


def firebird_client(container, work):
    # Private CPython driver dependencies from the exact running image.
    directory = work / "fbclient"
    directory.mkdir(mode=0o700)
    lib = "/lib/x86_64-linux-gnu/"
    for path in ("/opt/firebird/lib/libfbclient.so.2", lib + "libncurses.so.5",
                 lib + "libtinfo.so.5", lib + "libtommath.so.0"):
        subprocess.run(["docker", "cp", "-L", container + ":" + path, directory], check=True, timeout=60)
    return directory


def validate_reference(kind, path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if sorted(row["method"] for row in rows) != sorted(CASES[kind]):
        raise ValueError("Unexpected reference labels")
    for row in rows:
        source = row["method"].rsplit(".", 2)[0].replace(".", "/") + ".py"
        if (row["outcome"], row["source"], row["backend"], row["version"], row["driver_version"]) != (
                "passed", source, kind, VERSIONS[kind], DRIVERS[kind]):
            raise ValueError(f"Unexpected reference evidence {row}")
    return rows


def run(archive, work, reports):
    _, expected = plan()
    source = maria.django_source(archive, work)
    python = python_env(work)
    reports.mkdir(parents=True, exist_ok=True)
    native = work / "native"
    native.mkdir()
    for path in [*OVERLAY.glob("*.blood"), *(OVERLAY / "manifest").glob("package.*")]:
        shutil.copyfile(path, native / path.name)
    env = {**os.environ, "BLOOD_JOBS": "1", "BLOOD_NO_VERDICT_CACHE": "1"}
    platform.check(native, env)
    reference = []
    with ExitStack() as stack:
        for kind, methods in CASES.items():
            container, port, auth = stack.enter_context(service(kind))
            env.update(auth)
            env["BRIAR_" + kind.upper() + "_ID"] = container
            config = {**os.environ, **auth, "BRIAR_TEST_PORT": port, "BRIAR_DJANGO_SOURCE": str(source),
                      "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": f"{source}:{source / 'tests'}"}
            if kind == "firebird":
                config["LD_LIBRARY_PATH"] = str(firebird_client(container, work))
            report = reports / (kind + ".csv")
            subprocess.run([python, OVERLAY / "reference.py", kind, report, *methods],
                           check=True, env=config, cwd=work, timeout=360)
            reference.extend(validate_reference(kind, report))
        with (reports / "runtime.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=reference[0].keys())
            writer.writeheader()
            writer.writerows(reference)
        for mode in platform.ports.PRIMARY:
            with (reports / (mode + ".json")).open("xb") as stream:
                subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                               cwd=native, env=env, stdout=stream, check=True, timeout=600)
    platform.finish(plan, KIND, expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    if args.audit:
        print(json.dumps(audit(), indent=2))
    else:
        if not args.reports:
            parser.error("--reports requires a fresh directory")
        with tempfile.TemporaryDirectory(prefix="briar-thirdparty-") as work:
            run(args.archive, Path(work), args.reports.resolve())


if __name__ == "__main__":
    main()
