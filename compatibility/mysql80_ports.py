"""Replay the pre-8.0.31 MySQL set-operation check on a temporary local Unix socket."""
import argparse
from contextlib import contextmanager
import csv
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

import mariadb_ports as client
import platform_ports as platform

ROOT = platform.ROOT
OVERLAY = ROOT / "mysql80"
LOCK = OVERLAY / "ubuntu-amd64.lock"
VERSION = "8.0.28-0ubuntu4"
# First eight packages come from Jammy main binary-amd64/Packages.xz, verified
# against Ubuntu's signed GA InRelease. The last three client entries use the
# Noble lock already used for the mariadb suite on the Ubuntu 24.04 host.
LOCK_SHA = "f4f91220ab68728aa3efea65087d341aee24ab8ccbf4a6c60c1e4c8a6f6108f3"


def labels():
    return ("queries.test_qs_combinators.QuerySetSetOperationTests.test_unsupported_intersection_raises_db_error",)


def client_files():
    return sorted(p for p in client.OVERLAY.glob("*.blood") if not p.name.endswith("_tests.blood"))


def dependencies():
    if hashlib.sha256(LOCK.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != LOCK_SHA:
        raise ValueError("Unexpected MySQL 8.0.28 package lock")
    return [
        Path(__file__).resolve(), LOCK, Path(client.__file__).resolve(), *client_files(),
        client.OVERLAY / "manifest/package.blood", client.OVERLAY / "session.c",
        client.FIXTURE / "prepare.py",
    ]


def plan():
    entries, summary = platform.identify("mysql80", set(labels()), dependencies())
    if set(entries) != set(labels()):
        raise ValueError("Expected one native port for every selected MySQL original")
    summary.update(server=VERSION, python_passed=len(entries), supports_select_intersection=False)
    return entries, summary


def audit():
    return platform.audit("mysql80", plan)


def validate_reference(rows, reasons):
    actual = [(r["runtime_name"], r["defining_method"], r["python"]) for r in rows]
    if sorted(actual) != sorted((name, name, "passed") for name in labels()) or reasons != []:
        raise ValueError("Expected one original pass per MySQL 8.0.28 case and no skips")


_PROBE = """
import json, os, time
import MySQLdb
sock = os.environ["BRIAR_SOCKET_PATH"]
for attempt in range(150):
    try:
        db = MySQLdb.connect(user=os.environ["BRIAR_SOCKET_USER"], unix_socket=sock, connect_timeout=3)
    except MySQLdb.OperationalError as exc:
        if exc.args[0] != 2002 or attempt == 149:
            raise
        time.sleep(0.1)
    else:
        break
try:
    with db.cursor() as c:
        c.execute('SELECT VERSION(),@@skip_networking,@@port,@@local_infile,@@secure_file_priv,@@socket')
        version, offline, port, uploads, files, actual = c.fetchone()
        c.execute("SELECT COUNT(*) FROM information_schema.plugins "
                  "WHERE plugin_name='mysqlx' AND plugin_status='ACTIVE'")
        plugins, = c.fetchone()
        print(json.dumps(dict(server=version, skip_networking=offline, port=port, local_infile=uploads,
                              secure_file_priv=files, socket_matches=actual == sock, mysqlx_active=plugins)))
finally:
    db.close()
"""


_SETTINGS = """
import os
from replay_settings import DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ, TEST_RUNNER
DATABASES = {
    alias: {
        "ENGINE": "django.db.backends.mysql", "NAME": name,
        "USER": os.environ["BRIAR_SOCKET_USER"], "HOST": os.environ["BRIAR_SOCKET_PATH"],
        "OPTIONS": {"charset": "utf8mb4"},
    }
    for alias, name in (("default", "briar80"), ("other", "briar80other"))
}
"""


def verify_server(data):
    if data != dict(server=VERSION, skip_networking=1, port=0, local_infile=0,
                    secure_file_priv="NULL", socket_matches=True, mysqlx_active=0):
        raise ValueError(f"Incorrect server or insufficient isolation: {data}")


@contextmanager
def _server(usr):
    # No host config, no TCP listeners (including X protocol), no shared user
    # credentials. The only test login is bound to the local OS account.
    user = pwd.getpwuid(os.getuid()).pw_name
    if os.getuid() == 0 or not re.fullmatch(r"[a-zA-Z0-9._-]{1,32}", user):
        raise RuntimeError("Run as an ordinary Linux user with a simple username")
    with tempfile.TemporaryDirectory(prefix="briar80-", dir="/tmp") as tmp:
        base = Path(tmp)
        sock = base / "db.sock"
        env = dict(PATH="/usr/bin:/bin", HOME=tmp, TMPDIR=tmp, LANG="C.UTF-8",
                   LD_LIBRARY_PATH=str(usr / "lib/x86_64-linux-gnu"))
        command = [
            usr / "sbin/mysqld", "--no-defaults", f"--basedir={usr}", f"--datadir={base/'data'}",
            f"--tmpdir={base}", f"--socket={sock}", f"--pid-file={base/'pid'}",
            "--skip-networking", "--mysqlx=OFF", "--skip-name-resolve", "--local-infile=0",
            "--secure-file-priv=NULL", "--skip-log-bin", "--performance-schema=OFF",
            "--innodb-buffer-pool-size=32M", "--innodb-log-file-size=8M", "--max-connections=10",
        ]
        # Keep server startup output private. It contains a random expired
        # initial administrator password that is never used by the runner.
        with (base / "server.log").open("xb") as log:
            subprocess.run([*command, "--initialize"], cwd=base, env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=90)
            init = base / "session.sql"
            init.write_text(
                f"CREATE USER '{user}'@'localhost' IDENTIFIED WITH auth_socket;\n"
                "CREATE DATABASE briar80 CHARACTER SET utf8mb4;\n"
                f"GRANT ALL ON briar80.* TO '{user}'@'localhost';\n"
                f"GRANT ALL ON `test\\_briar80`.* TO '{user}'@'localhost';\n",
                encoding="utf-8")
            process = subprocess.Popen(
                [*command, "--plugin-load-add=auth_socket.so", f"--init-file={init}"],
                cwd=base, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                env.update(PYTHONPATH=str(usr / "lib/python3/dist-packages"),
                           BRIAR_SOCKET_PATH=str(sock), BRIAR_SOCKET_USER=user)
                raw = subprocess.check_output([sys.executable, "-B", "-c", _PROBE], cwd=base,
                                              env=env, timeout=30)
                probe = json.loads(raw)
                verify_server(probe)
                yield base, env, probe
                if process.poll() is not None:
                    raise RuntimeError("Private MySQL server stopped unexpectedly")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=45)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                        raise


def _run_original(base, env, source, reports):
    (base / "mysql80_settings.py").write_text(_SETTINGS, encoding="utf-8")
    outputs = {"BRIAR_REASONS": str(reports / "reasons.json"),
               "BRIAR_RUNTIME_CSV": str(reports / "results.csv")}
    path = (base, source, ROOT / "compatibility", ROOT / "scripts", env["PYTHONPATH"])
    with (reports / "replay.log").open("xb") as log:
        subprocess.run(
            [sys.executable, "-B", "runtests.py", "--parallel=1", "--verbosity=2",
             "--settings=mysql80_settings", *labels()],
            env=dict(env, **outputs, PYTHONPATH=os.pathsep.join(map(str, path))),
            cwd=source / "tests", stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
    with (reports / "results.csv").open(newline="", encoding="utf-8") as file:
        validate_reference(csv.DictReader(file), json.loads((reports / "reasons.json").read_bytes()))


def prepare_native(kind, work, usr, env):
    native = platform.prepare(kind, work)
    for source in client_files():
        target = native / source.name
        if target.exists():
            raise ValueError(f"Conflicting client source {source}")
        shutil.copyfile(source, target)
    shutil.copyfile(client.OVERLAY / "manifest/package.blood", native / "package.blood")
    libs = native / "native"
    lib = usr / "lib/x86_64-linux-gnu"
    include = usr / "include"
    shutil.copyfile(lib / "libmysqlclient.so.21", libs / "libmysqlclient.so")
    obj = work / "session.o"
    subprocess.run(["clang-18", "-std=c17", "-Wall", "-Wextra", "-Werror", "-fPIC", "-O2",
                    "-I", include, "-I", include / "mysql", "-c", client.OVERLAY / "session.c",
                    "-o", obj], check=True)
    subprocess.run(["ar", "rcs", libs / "libbriar_mariadb.a", obj], check=True)
    # Native worker environments may not propagate LD_LIBRARY_PATH.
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


def prepare_server(packages, work):
    # Use the same hash-checking package extractor as the adjacent MariaDB
    # runner with this fixture's separate Jammy/Noble list, in a fresh copy.
    sysroot = work / "sysroot"
    shutil.copyfile(client.FIXTURE / "prepare.py", work / "prepare.py")
    shutil.copyfile(LOCK, work / "ubuntu-noble-amd64.lock")
    subprocess.run([sys.executable, "-B", work / "prepare.py", sysroot, "--packages",
                    packages or work / "debs", *([] if packages else ["--download"])], check=True)
    return sysroot / "usr"


def run(archive, packages, work, reports):
    _, expected = plan()
    if os.getuid() == 0 or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use an ordinary user and the locked CPython 3.12 environment")
    source = client.django_source(archive, work)
    if source.name != "django-5.2.20":
        raise ValueError("Expected Django 5.2.20")
    usr = prepare_server(packages, work)
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1")
    for key in list(env):
        if key.startswith(("MYSQL_", "MARIADB_")):
            del env[key]
    native = prepare_native("mysql80", work, usr, env)
    reports.mkdir(parents=True, exist_ok=False)
    with _server(usr) as (base, private, probe):
        (reports / "probe.json").write_text(json.dumps(probe, sort_keys=True, indent=2) + "\n")
        _run_original(base, private, source, reports)
        env.update({key: private[key] for key in ("BRIAR_SOCKET_PATH", "BRIAR_SOCKET_USER", "LD_LIBRARY_PATH")})
        for mode in platform.ports.PRIMARY:
            with (reports / (mode + ".json")).open("xb") as stream:
                subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                               cwd=native, env=env, stdout=stream, check=True, timeout=600)
    platform.finish(plan, "mysql80", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the Django sdist from uv.lock")
    parser.add_argument("--packages", type=Path, help="Local directory with all the locked .deb files")
    parser.add_argument("--reports", type=Path, help="New directory for original and native results")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-mysql80-", dir="/tmp") as directory:
        work = Path(directory)
        run(args.archive, args.packages, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
