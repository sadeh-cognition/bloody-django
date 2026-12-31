"""Prove a stopped Polls database survives an offline round trip."""
import contextlib
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from check_apps import POLLS, command, serve, send
from check_supervision import vote


def snapshot(action, *args):
    tool = Path(__file__).with_name("snapshot.py")
    result = subprocess.run(
        [sys.executable, tool, action, *args], text=True, capture_output=True, timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"snapshot {action} failed: {result.stderr}")
    return json.loads(result.stdout)


def inspect(db, expected_votes):
    with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert conn.execute("SELECT id,votes FROM polls_choice WHERE votes<>0").fetchall() == [
            (13, expected_votes)
        ]
        return list(conn.iterdump())


def exercise(work):
    db = work / "polls.db"
    backup = work / "polls.snapshot"
    restored = work / "restored.db"
    for action in ("migrate", "seed"):
        command(POLLS, action, db)
    with serve(POLLS, db) as port:
        vote(port)
    before = inspect(db, 1)
    digest = snapshot("save", db, backup)["sha256"]
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == digest
    assert snapshot("verify", backup, "--sha256", digest)["sha256"] == digest
    # Change the original after saving to distinguish the two histories.
    with serve(POLLS, db) as port:
        vote(port)
    original = inspect(db, 2)
    result = snapshot("restore", backup, restored, "--sha256", digest)
    assert result["sha256"] == digest
    assert result["restored_sha256"] == hashlib.sha256(restored.read_bytes()).hexdigest()
    assert inspect(restored, 1) == before
    with serve(POLLS, restored) as port:
        send(port, "/health/ready/")
        vote(port)
        vote(port)
    inspect(restored, 3)
    assert inspect(db, 2) == original
    assert inspect(backup, 1) == before
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == digest
    print("Polls snapshot restored to an independent writable database with all rows intact")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="briar-snapshot-") as directory:
        exercise(Path(directory))
