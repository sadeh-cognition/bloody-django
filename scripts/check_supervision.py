"""Exercise automatic recovery of a temporary loopback backend under user systemd."""
import argparse
import configparser
import contextlib
import hashlib
from http.cookies import SimpleCookie
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import time
import uuid

from check_apps import POLLS, command, send
from check_deployment import ports

ROOT = Path(__file__).resolve().parents[1]


def manager(*args, check=True):
    return subprocess.run(
        ["systemctl", "--user", *args], text=True, capture_output=True, check=check, timeout=40,
    )


def wait_ready(unit, port, previous=0):
    until = time.monotonic() + 20
    while time.monotonic() < until:
        result = manager("show", unit, "-p", "MainPID", "-p", "NRestarts", "-p", "ActiveState")
        info = dict(line.split("=", 1) for line in result.stdout.splitlines())
        pid = int(info["MainPID"])
        if info["ActiveState"] == "active" and pid and pid != previous:
            try:
                send(port, "/health/live/")
                send(port, "/health/ready/")
            except ConnectionError:
                pass
            else:
                return pid, int(info["NRestarts"])
        time.sleep(0.1)
    raise TimeoutError("Supervised service did not reach readiness")


def vote(port):
    headers, page = send(port, "/polls/7/")
    secret = SimpleCookie(headers["Set-Cookie"])["csrftoken"].value
    token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', page)[1]
    form = {"choice": "13", "csrfmiddlewaretoken": token}
    reply, _ = send(port, "/polls/7/vote/", 302, form, Cookie="csrftoken=" + secret)
    assert reply["Location"] == "/polls/7/results/"


def supervise(work):
    config = configparser.ConfigParser(interpolation=None)
    config.read(ROOT / "deploy/briar.service")
    service = config["Service"]
    assert service["Restart"] == "on-failure" and service["RestartSec"] == "2s"
    assert service["TimeoutStopSec"] == "30s"
    db = work / "polls.db"
    for action in ("migrate", "seed"):
        command(POLLS, action, db)
    unit = f"briar-restart-test-{uuid.uuid4().hex}.service"
    port, _, _ = ports()
    # Restrict the transient service to these explicit values. Do not copy
    # ExecStart, credentials, paths or environment files from the system unit.
    args = [
        "systemd-run", "--user", "--collect", "--quiet", "--service-type=exec",
        "--unit", unit, "--working-directory", str(work), "--setenv=BRIAR_WORKERS=4",
        "-p", "Restart=on-failure", "-p", "RestartSec=2s", "-p", "TimeoutStopSec=30s",
        "-p", "UMask=0077", "-p", "NoNewPrivileges=yes", "-p", "LimitCORE=0",
        "-p", "StandardOutput=null", "-p", "StandardError=null",
        "-p", "StartLimitIntervalSec=300", "-p", "StartLimitBurst=2",
        "-p", "RuntimeMaxSec=90s", str(POLLS), "serve", str(port), str(db),
    ]
    try:
        subprocess.run(args, check=True, timeout=20)
        original, restarts = wait_ready(unit, port)
        assert not restarts
        vote(port)
        start = time.monotonic()
        manager("kill", "--kill-whom=main", "--signal=SIGKILL", unit)
        _, restarts = wait_ready(unit, port, original)
        elapsed = time.monotonic() - start
        assert restarts == 1
        assert "Yes — 1 vote" in send(port, "/polls/7/results/")[1]
        vote(port)
        assert "Yes — 2 vote" in send(port, "/polls/7/results/")[1]
    finally:
        manager("stop", unit, check=False)
        if manager("is-active", "--quiet", unit, check=False).returncode == 0:
            raise RuntimeError(f"Transient service {unit} is still active")
    with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert conn.execute("SELECT id,votes FROM polls_choice WHERE votes<>0").fetchall() == [(13, 2)]
    return dict(restarts=restarts, recovery_seconds=round(elapsed, 3), votes=2,
                manager="systemd --user", restart_readiness_and_integrity="passed")


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    digest = hashlib.sha256(POLLS.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="briar-supervisor-") as directory:
        result = supervise(Path(directory))
    assert hashlib.sha256(POLLS.read_bytes()).hexdigest() == digest
    output = json.dumps(dict(binary_sha256=digest, **result), indent=2) + "\n"
    if args.report:
        args.report.write_text(output)
    print(output)


if __name__ == "__main__":
    main()
