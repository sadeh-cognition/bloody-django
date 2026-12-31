"""Interrupt disposable Polls backends while clients have outstanding writes."""
import argparse
import contextlib
import hashlib
import http.client
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from urllib.parse import urlencode

from check_apps import POLLS, command, send
from check_deployment import IP, ports, process


def round_trip(work, delay):
    db = work / "polls.db"
    for action in ("migrate", "seed"):
        command(POLLS, action, db)
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRIAR_")}
    env["BRIAR_WORKERS"] = "4"
    port, restarted, _ = ports()
    wrote = 0
    unknown = 0
    with process([POLLS, "serve", str(port), db], work, port, env=env) as backend:
        headers, page = send(port, "/polls/7/")
        secret = SimpleCookie(headers["Set-Cookie"])["csrftoken"].value
        token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', page)[1]
        fields = {"choice": "13", "csrfmiddlewaretoken": token}
        cookie = "csrftoken=" + secret
        vote = "/polls/7/vote/"
        send(port, vote, 302, fields, Cookie=cookie)
        wrote += 1
        with contextlib.ExitStack() as stack:
            clients = []
            for _ in range(4):
                client = http.client.HTTPConnection(IP, port, timeout=5)
                stack.callback(client.close)
                client.request("POST", vote, urlencode(fields), {
                    "Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded",
                })
                clients.append(client)
            # Kill only the server in this temporary directory. The race
            # never assumes where inside SQLite a request was interrupted.
            time.sleep(delay)
            backend.kill()
            backend.wait(timeout=10)
            for client in clients:
                try:
                    reply = client.getresponse()
                    assert reply.status == 302 and reply.headers["Location"] == "/polls/7/results/"
                    wrote += 1
                except (ConnectionError, http.client.BadStatusLine):
                    unknown += 1

    with process([POLLS, "serve", str(restarted), db], work, restarted, env=env):
        send(restarted, "/health/live/")
        send(restarted, "/health/ready/")
        rendered = send(restarted, "/polls/7/results/")[1]
        send(restarted, vote, 302, fields, Cookie=cookie)
        wrote += 1

    with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        total, = conn.execute("SELECT votes FROM polls_choice WHERE id=13").fetchone()
        assert conn.execute("SELECT COUNT(*) FROM polls_choice WHERE id<>13 AND votes<>0").fetchone() == (0,)
        assert f"Yes — {total - 1} vote" in rendered
        assert wrote <= total <= wrote + unknown, (wrote, total, unknown)
    return dict(delay_ms=delay * 1000, acknowledged=wrote, interrupted=unknown, persisted=total)


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    digest = hashlib.sha256(POLLS.read_bytes()).hexdigest()
    results = []
    for delay in (0, .002, .010, .025, .050):
        with tempfile.TemporaryDirectory(prefix="briar-recovery-") as directory:
            results.append(round_trip(Path(directory), delay))
    assert hashlib.sha256(POLLS.read_bytes()).hexdigest() == digest
    output = json.dumps({"binary_sha256": digest, "trials": results,
                         "restart_readiness_and_integrity": "passed"}, indent=2)
    if args.report:
        args.report.write_text(output + "\n")
    print(output)
    print("PASS restart, readiness, acknowledged writes, bounded ambiguous outcomes and integrity")


if __name__ == "__main__":
    main()
