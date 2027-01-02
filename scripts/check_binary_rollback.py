"""Rehearse a compatible Polls binary upgrade and rollback on private SQLite copies."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time

from check_apps import POLLS, send
from check_deployment import ports, process
from check_snapshot import inspect, snapshot
from check_supervision import vote


def digest(binary):
    return sha256(binary.read_bytes()).hexdigest()


def copy_stopped(source, directory, step, votes):
    backup = directory / (step + ".snapshot")
    target = directory / (step + ".db")
    original = inspect(source, votes)
    checksum = snapshot("save", source, backup)["sha256"]
    assert checksum == digest(backup)
    snapshot("verify", backup, "--sha256", checksum)
    result = snapshot("restore", backup, target, "--sha256", checksum)
    assert result["restored_sha256"] == digest(target)
    assert inspect(target, votes) == original == inspect(source, votes)
    return target


def check(previous, work, workers):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRIAR_")}
    env["BRIAR_WORKERS"] = str(workers)
    work.mkdir()
    totals = []
    acknowledgements = []

    def manage(binary, action, database):
        subprocess.run([binary, action, database], cwd=work, env=env, check=True, timeout=30)

    def serve_and_vote(binary, database, before):
        port = ports()[0]
        with process([binary, "serve", str(port), database], work, port, env=env) as backend:
            send(port, "/health/live/")
            send(port, "/health/ready/")
            if before:
                assert f"Yes — {before} vote" in send(port, "/polls/7/results/")[1]
            vote(port)
            acknowledgements.append(port)
            assert f"Yes — {before+1} vote" in send(port, "/polls/7/results/")[1]
            assert backend.poll() is None
        assert backend.returncode == 0
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            total, = db.execute("SELECT votes FROM polls_choice WHERE id=13").fetchone()
        totals.append(total)
        assert total == len(acknowledgements)
        return inspect(database, before + 1)

    original = work / "previous.db"
    manage(previous, "migrate", original)
    manage(previous, "seed", original)
    first = serve_and_vote(previous, original, 0)
    candidate = copy_stopped(original, work, "upgrade", 1)
    manage(POLLS, "upgrade", candidate)
    second = serve_and_vote(POLLS, candidate, 1)
    assert inspect(original, 1) == first

    # Start the previous binary on a snapshot taken AFTER candidate writes.
    # Restoring the pre-upgrade backup here would silently lose vote two.
    start = time.monotonic()
    rollback = copy_stopped(candidate, work, "rollback", 2)
    third = serve_and_vote(previous, rollback, 2)
    elapsed = time.monotonic() - start
    assert inspect(candidate, 2) == second
    resumed = copy_stopped(rollback, work, "resume", 3)
    manage(POLLS, "upgrade", resumed)
    serve_and_vote(POLLS, resumed, 3)
    assert inspect(rollback, 3) == third
    return dict(workers=workers, votes_after_each_switch=totals,
                acknowledged=len(acknowledgements), persisted=totals[-1], rollback_trial_seconds=round(elapsed, 3))


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path, help="Trusted, locally verified prior Polls executable")
    parser.add_argument("--previous-sha256", required=True, help="Digest from the verified prior release")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    previous = args.previous.resolve(strict=True)
    old, new = digest(previous), digest(POLLS)
    if old != args.previous_sha256 or old == new:
        raise SystemExit("Expected a distinct previous binary with the specified digest")
    with tempfile.TemporaryDirectory(prefix="briar-switch-") as directory:
        trials = [check(previous, Path(directory) / str(n), n) for n in (0, 4)]
    if (digest(previous), digest(POLLS)) != (old, new):
        raise SystemExit("An executable changed during the comparison")
    result = json.dumps(dict(previous_sha256=old, candidate_sha256=new, trials=trials), indent=2) + "\n"
    if args.report:
        with args.report.open("x") as stream:
            stream.write(result)
    print(result, end="")


if __name__ == "__main__":
    main()
