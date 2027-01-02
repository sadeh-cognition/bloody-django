"""Replay the SKIP LOCKED boundary on Debian's pinned, socket-only MariaDB 10.5."""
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
import tempfile
import urllib.request

import mariadb_ports as maria
import platform_ports as platform

LOCK = platform.ROOT / "maria105/reference/amd64.lock"
LOCK_SHA256 = "e21cc35f1ea2d4d36dd324e6a9063c055418912f9bec6e2cad399da56e8cf3d9"
VERSION = "10.5.23-MariaDB-0+deb11u1"
SHARED = [maria.OVERLAY / name for name in ("maria_session.blood", "maria_select.blood", "maria_update.blood")]
MANIFEST = maria.OVERLAY / "manifest/package.blood"
BRIDGE = maria.OVERLAY / "session.c"


def labels():
    return {"select_for_update.tests.SelectForUpdateTests.test_unsupported_skip_locked_raises_error"}


def plan():
    if hashlib.sha256(LOCK.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != LOCK_SHA256:
        raise ValueError("Unexpected MariaDB 10.5 dependency lock")
    candidates, supported = maria.baseline()
    if not labels() <= candidates - supported:
        raise ValueError("MariaDB 10.5 must cover a skipped 10.11 case")
    entries, summary = platform.identify("maria105", labels(), [
        Path(__file__).resolve(), Path(maria.__file__).resolve(), LOCK, MANIFEST, BRIDGE, *SHARED,
        *(maria.FIXTURE / f for f in ("labels", "passed", "run", "bootstrap.py")),
    ])
    if set(entries) != labels():
        raise ValueError("Incomplete MariaDB 10.5 suite")
    summary.update(server=VERSION, python_passed=len(entries), python_skipped=0,
                   reference_passes=sorted(labels()), reference_skips=[])
    return entries, summary


def audit():
    return platform.audit("maria105", plan)


def validate_reference(rows, reasons):
    actual = maria.replay_skips.reconcile({n: n for n in labels()}, rows, reasons)
    if any(status != "passed" for status, _ in actual.values()):
        raise ValueError("Expected one original MariaDB 10.5 pass for every method")


def verify_server(folder):
    if (folder / "server.tsv").read_text().strip().split("\t") != [VERSION, "1", "0"]:
        raise ValueError("Different MariaDB version or non-isolated server")


def prepare_server(work, packages):
    # The Debian server files are SHA-256 pinned to Bullseye's signed Release,
    # 2025-08-09, main/binary-amd64/Packages.xz. Use the same Noble 24.04
    # client headers and CPython driver as the 10.11 replay. Never install
    # packages, run maintainer scripts, or start a system service.
    sysroot = work / "sysroot"
    sysroot.mkdir()
    folder = packages if packages is not None else work / "debs"
    if packages is None:
        folder.mkdir()
    for line in LOCK.read_text().splitlines():
        digest, url = line.split()
        if not url.startswith(("https://deb.debian.org/debian/pool/", "https://archive.ubuntu.com/ubuntu/pool/")):
            raise ValueError("Unexpected package source")
        name = Path(url).name
        path = folder / name
        if packages is None:
            with urllib.request.urlopen(url, timeout=90) as response:
                data = response.read(64 * 1024 * 1024)
        else:
            data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{name} checksum mismatch")
        # Extract the already-verified bytes, even in offline mode.
        subprocess.run(["dpkg-deb", "-x", "-", sysroot], input=data, check=True)
    return sysroot


def prepare_client(work, usr, env):
    native = platform.prepare("maria105", work)
    for shared in SHARED:
        if (native / shared.name).exists():
            raise ValueError(f"Conflicting source {shared.name}")
        shutil.copyfile(shared, native / shared.name)
    shutil.copyfile(MANIFEST, native / "package.blood")
    libs = native / "native"
    lib = usr / "lib/x86_64-linux-gnu"
    include = usr / "include"
    shutil.copyfile(lib / "libmysqlclient.so.21", libs / "libmysqlclient.so")
    obj = work / "session.o"
    subprocess.run(["clang-18", "-std=c17", "-Wall", "-Wextra", "-Werror", "-fPIC", "-O2",
                    "-I", include, "-I", include / "mysql", "-c", BRIDGE, "-o", obj], check=True)
    subprocess.run(["ar", "rcs", libs / "libbriar_mariadb.a", obj], check=True)
    # Native cohorts may run without LD_LIBRARY_PATH. Only the ephemeral
    # test binaries may resolve libraries in this private, pinned directory.
    if any(c in str(lib) for c in ",:\n"):
        raise ValueError("Unsupported library path")
    compiler = work / "private-cc"
    compiler.write_text(
        '#!/bin/bash\nfor arg in "$@"; do case "$arg" in -c|-v|--version|-E) '
        'exec /usr/bin/clang-18 "$@";; esac; done\n'
        'exec /usr/bin/clang-18 "$@" -Wl,--disable-new-dtags,-rpath,' + shlex.quote(str(lib)) + '\n',
        encoding="utf-8")
    compiler.chmod(0o700)
    env["BLOOD_CC"] = str(compiler)
    platform.check(native, env)
    return native


def run(archive, packages, work, reports):
    _, expected = plan()
    if os.getuid() == 0 or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use an ordinary user and the locked CPython 3.12 environment")
    source = maria.django_source(archive, work)
    sysroot = prepare_server(work, packages)
    env = {**os.environ, "BRIAR_MARIADB_SYSROOT": str(sysroot), "BRIAR_DJANGO_SOURCE": str(source),
           "BRIAR_COMPATIBILITY": str(platform.ROOT / "compatibility"), "BRIAR_PYTHON": sys.executable,
           "BLOOD_NO_VERDICT_CACHE": "1", "BRIAR_TEST_MODES": "release asan"}
    env.pop("BRIAR_NATIVE", None)
    reports.mkdir(parents=True, exist_ok=True)
    selection = work / "selected"
    selection.write_text("".join(n + "\n" for n in sorted(labels())), encoding="utf-8")
    reference = reports / "django"
    command = ["bash", maria.FIXTURE / "run"]
    subprocess.run([*command, reference, selection], env=env, check=True)
    verify_server(reference)
    with (reference / "runtime.csv").open(newline="", encoding="utf-8") as file:
        validate_reference(list(csv.DictReader(file)), json.loads((reference / "skip-reasons.json").read_bytes()))
    env["BRIAR_NATIVE"] = str(prepare_client(work, sysroot / "usr", env))
    native = reports / "blood"
    subprocess.run([*command, native, selection], env=env, check=True)
    verify_server(native)
    platform.finish(plan, "maria105", expected, native)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=Path, help="Local directory with the eight locked .deb files")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-maria105-") as directory:
        work = Path(directory).resolve()
        run(args.archive, args.packages, work, (args.reports or work / "reports").resolve())


if __name__ == "__main__":
    main()
