"""Exercise two local Polls processes writing to the same disposable SQLite file."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from threading import Barrier

from check_apps import POLLS, command, send, serve
from check_snapshot import snapshot


def cast(port, choice, count, ready):
    headers, page = send(port, "/polls/7/")
    cookie = SimpleCookie(headers["Set-Cookie"])["csrftoken"].value
    token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', page)[1]
    form = {"choice": str(choice), "csrfmiddlewaretoken": token}
    ready.wait(timeout=20)
    for _ in range(count):
        headers, _ = send(port, "/polls/7/vote/", 302, form, Cookie="csrftoken=" + cookie)
        assert headers["Location"] == "/polls/7/results/"
    send(port, "/polls/7/vote/", 403, {"choice": str(choice)})
    return count


def inspect(path, yes, no):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT id,votes FROM polls_choice WHERE votes<>0 ORDER BY id").fetchall() == [
            (13, yes), (14, no)
        ]
        return list(db.iterdump())


def check(work):
    binary = hashlib.sha256(POLLS.read_bytes()).hexdigest()
    db = work / "polls.sqlite"
    for action in ("migrate", "seed"):
        command(POLLS, action, db)
    os.environ["BRIAR_WORKERS"] = "4"
    barrier = Barrier(8)
    with serve(POLLS, db, include_pid=True) as (first, one):
        with serve(POLLS, db, include_pid=True) as (second, two):
            assert one != two and first != second
            with ThreadPoolExecutor(max_workers=8) as pool:
                tasks = [
                    (choice, pool.submit(cast, port, choice, count, barrier))
                    for port, count in ((first, 40), (second, 48))
                    for choice in (13, 14, 13, 14)
                ]
                yes, no = (sum(task.result() for c, task in tasks if c == i) for i in (13, 14))
            assert yes == no == 176
            for port in (first, second):
                page = send(port, "/polls/7/results/")[1]
                assert f"Yes — {yes} votes" in page and f"No — {no} votes" in page
        # The surviving process must continue writing after its peer stops.
        assert cast(first, 13, 3, Barrier(1)) == 3
    before = inspect(db, yes + 3, no)
    backup, restored = work / "backup", work / "restored.sqlite"
    digest = snapshot("save", db, backup)["sha256"]
    snapshot("restore", backup, restored, "--sha256", digest)
    assert inspect(restored, yes + 3, no) == before
    with serve(POLLS, restored) as port:
        send(port, "/health/ready/")
        assert cast(port, 14, 1, Barrier(1)) == 1
    inspect(restored, yes + 3, no + 1)
    assert inspect(db, yes + 3, no) == before
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == digest
    assert hashlib.sha256(POLLS.read_bytes()).hexdigest() == binary
    return dict(binary_sha256=binary, processes=2, workers_per_process=4, clients=8,
                concurrent_votes=[yes, no], original_after_peer_exit=[yes + 3, no],
                restored_after_write=[yes + 3, no + 1], denied=10, integrity="passed",
                external_approval="pending")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-writers-") as directory:
        output = json.dumps(check(Path(directory)), indent=2) + "\n"
    if args.report:
        with args.report.open("x", encoding="utf-8") as report:
            report.write(output)
    print(output, end="")
