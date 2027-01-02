"""Replay Django's Watchman-specific methods over a private Unix socket.

Linux x86_64, Ubuntu 24.04, Python 3.12.13 via uv, apt-get and dpkg-deb.
The optional command after -- runs under the same isolated daemon.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
import time

PACKAGES = {'libpcre3_2%3a8.39-15build1_amd64.deb': '62b2ea8d178a59495df00b777660377e0fb8d716be3fc552439796f77f515d43', 'python3-pywatchman_4.9.0-7build4_amd64.deb': '19494a8533e366f45c7c23780e9807303df2ec2913483090b87db33cd652694e', 'watchman_4.9.0-7build4_amd64.deb': 'b043bdeaef144ea68fe8423d2e19fa7c3c9b40789609d8bdc3925d62af144ec2'}
PREFIX = "utils_tests.test_autoreload.WatchmanReloaderTests."
CASES = [
    'test_check_availability',
    'test_check_availability_lower_version',
    'test_check_server_status',
    'test_check_server_status_raises_error',
    'test_pywatchman_not_available',
    'test_setting_timeout_from_environment_variable',
    'test_update_watches_raises_exceptions',
    'test_watch_glob_ignores_non_existing_directories_two_levels',
    'test_watch_glob_multiple_patterns',
    'test_watch_glob_uses_existing_parent_directories',
    'test_watched_roots_contains_directory_globs',
    'test_watched_roots_contains_files',
    'test_watched_roots_contains_sys_path',
]

def cli(env, *args):
    command = [env["BRIAR_WATCHMAN_BIN"], "--no-spawn", "--no-local", "--no-pretty",
               "--sockname=" + env["WATCHMAN_SOCK"], *args]
    p = subprocess.run(command, cwd=env["BRIAR_WATCHMAN_ROOT"], env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
    if p.returncode:
        raise RuntimeError(f"Watchman client error: {p.stderr or p.stdout}")
    result = json.loads(p.stdout)
    if "error" in result:
        raise RuntimeError(result["error"])
    return result


@contextmanager
def server(sysroot, logs):
    """Start a foreground daemon and allow only marked temporary roots."""
    with TemporaryDirectory(prefix="briar.wm.", dir="/tmp") as name:
        private = Path(name)
        home = private / "home"
        home.mkdir(mode=0o700)
        fixtures = private / "fixtures"
        fixtures.mkdir(mode=0o700)
        marker = ".briar-test-" + secrets.token_hex(16)
        (fixtures / marker).touch()
        config = private / "global.json"
        config.write_text(json.dumps({"enforce_root_files": True, "root_files": [marker]}))
        sock = private / "service.sock"
        binary = sysroot / "usr/bin/watchman"
        env = dict(os.environ, WATCHMAN_CONFIG_FILE=str(config), WATCHMAN_SOCK=str(sock),
                   WATCHMAN_STATE_DIR=str(private), BRIAR_WATCHMAN_BIN=str(binary),
                   BRIAR_WATCHMAN_ROOT=str(fixtures), TMPDIR=str(fixtures),
                   TMP=str(fixtures), TEMP=str(fixtures), HOME=str(home),
                   LD_LIBRARY_PATH=f"{sysroot}/lib/x86_64-linux-gnu:{sysroot}/usr/lib/x86_64-linux-gnu",
                   PATH=f"{binary.parent}:" + os.environ["PATH"])
        args = [str(binary), "--foreground", "--no-save-state", "--sockname=" + str(sock),
                "--logfile=" + str(logs / "watchman.log"), "--statefile=" + str(private / "state"),
                "--pidfile=" + str(private / "server.pid")]
        with (logs / "daemon.log").open("wb") as stream:
            proc = subprocess.Popen(args, cwd=private, env=env, stdin=subprocess.DEVNULL,
                                    stdout=stream, stderr=subprocess.STDOUT, umask=0o077)
            try:
                for _ in range(150):
                    if proc.poll() is not None:
                        raise RuntimeError("Daemon exited during startup; see daemon.log and watchman.log")
                    if sock.is_socket():
                        break
                    time.sleep(.02)
                else:
                    raise RuntimeError("Daemon did not create its private socket")
                if sock.stat().st_uid != os.getuid() or stat.S_IMODE(private.stat().st_mode) != 0o700:
                    raise RuntimeError("Unexpected socket owner or permissions")
                version = cli(env, "version")
                if version.get("version") != "4.9.0" or cli(env,"get-pid")["pid"] != proc.pid:
                    raise RuntimeError("Unexpected Watchman build or process")
                if cli(env,"watch-list")["roots"] != []:
                    raise RuntimeError("Fresh Watchman state required")
                response = cli(env,"watch-project",str(fixtures))
                if response["watch"] != str(fixtures):
                    raise RuntimeError("Unexpected watch root")
                cli(env,"watch-del",str(fixtures))
                (logs / "daemon.json").write_text(json.dumps({"version": version, "probe": response}, indent=2))
                yield env
                roots = cli(env,"watch-list")["roots"]
                if any(not Path(p).resolve().is_relative_to(fixtures) for p in roots):
                    raise RuntimeError("Unexpected watch root")
                (logs / "final-roots.json").write_text(json.dumps(roots))
            finally:
                if proc.poll() is None:
                    try:
                        cli(env, "shutdown-server")
                        proc.wait(timeout=4)
                    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                        proc.terminate()
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
                if proc.returncode:
                    raise RuntimeError(f"Unexpected Watchman exit status {proc.returncode}")

def dependencies(tmp, packages):
    if packages is None:
        packages = tmp / "packages"
        packages.mkdir()
        pins = [name.rsplit("_", 1)[0].replace("_", "=", 1).replace("%3a", ":")
                for name in PACKAGES]
        subprocess.run(["apt-get", "download", *pins], cwd=packages, check=True)
    sysroot = tmp / "sysroot"
    for filename, digest in PACKAGES.items():
        deb = packages / filename
        if hashlib.sha256(deb.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Digest mismatch: {filename}")
        subprocess.run(["dpkg-deb", "-x", deb, sysroot], check=True)
    python = tmp / "venv/bin/python"
    subprocess.run(["uv", "venv", "--python", "3.12.13", python.parent.parent], cwd=tmp, check=True)
    subprocess.run(["uv", "pip", "install", "--no-deps", "--python", python,
                    "asgiref==3.14.0", "sqlparse==0.6.1"], cwd=tmp, check=True)
    return sysroot, python


def originals(django, logs, env, python, sysroot):
    labels = [PREFIX + name for name in CASES]
    tests = django / "tests"
    bindings = sysroot / "usr/lib/python3/dist-packages"
    penv = dict(env, PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
                PYTHONPATH=f"{bindings}:{django}:{tests}")
    version = subprocess.check_output(
        [python, "-c", "import django, pywatchman; print(django.get_version())"],
        text=True, cwd=tests, env=penv).strip()
    if version != "5.2.20":
        raise RuntimeError("Locked Django 5.2.20 required")
    result = subprocess.run(
        [python, "runtests.py", "--parallel", "1", "--settings=test_sqlite", "--verbosity", "2", *labels],
        cwd=tests, env=penv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)
    (logs / "reference.log").write_text(result.stdout)
    (logs / "labels.txt").write_text("\n".join(labels) + "\n")
    result.check_returncode()
    passed = re.findall(r"\((utils_tests\.test_autoreload\.WatchmanReloaderTests\.test_\w+)\) \.\.\. ok$",
                        result.stdout, re.M)
    if sorted(passed) != sorted(labels) or "Ran 13 tests" not in result.stdout:
        raise RuntimeError("Reference methods missing, skipped or failed; see reference.log")
    print("Watchman 4.9.0, Django 5.2.20: 13/13 passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--django", type=Path, required=True, help="Locked Django 5.2.20 source directory")
    parser.add_argument("--logs", type=Path, required=True, help="New evidence directory")
    parser.add_argument("--debs", type=Path, help="Use already cached pinned Ubuntu packages")
    parser.add_argument("--cwd", type=Path, default=Path.cwd(), help="Working directory for native command")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Optional native test command after --")
    args = parser.parse_args()
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("Requires Ubuntu 24.04 x86-64 packages")
    logs = args.logs.resolve()
    logs.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="briar.wm.build.", dir="/tmp") as work:
        tmp = Path(work)
        sysroot, python = dependencies(tmp, args.debs)
        source = tmp / "source"
        for name in ("tests", "django"):
            shutil.copytree(args.django / name, source / name, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        with server(sysroot, logs) as env:
            originals(source, logs, env, python, sysroot)
            command = args.command
            if command[:1] == ["--"]:
                command = command[1:]
            if command:
                subprocess.run(command, cwd=args.cwd, env=env, check=True)


if __name__ == "__main__":
    main()
