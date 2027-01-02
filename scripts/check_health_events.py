"""Exercise the local health monitor on a temporary service and SQLite database."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_apps import POLLS, command
from check_deployment import ports, process
from check_snapshot import inspect
from check_supervision import vote
from polls_health import observe, transition


def check(directory, workers):
    directory.mkdir()
    port = ports()[0]
    db = directory / "polls.db"
    saved = directory / "saved.db"
    for action in ("migrate", "seed"):
        command(POLLS, action, db)
    args = [POLLS, "serve", str(port), db]
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRIAR_")}
    env["BRIAR_WORKERS"] = str(workers)
    events = []

    def step(state, expected):
        last = events[-1]["state"] if events else None
        reading = observe(port)
        event = transition(last, reading)
        assert reading["state"] == state and event is not None and event["event"] == expected, reading
        events.append(event)
        assert transition(state, observe(port)) is None
        result = subprocess.run([sys.executable, "-B", Path(__file__).with_name("polls_health.py"), str(port)],
                                text=True, capture_output=True, timeout=15)
        assert result.returncode == (0 if state == "ready" else 1)
        assert json.loads(result.stdout)["state"] == state

    with process(args, directory, port, env=env):
        step("ready", "initial")
        vote(port)
        db.rename(saved)
        try:
            step("not_ready", "alert")
            assert not db.exists()
            assert (events[-1]["live"], events[-1]["ready"]) == (200, 503)
        finally:
            saved.rename(db)
        step("ready", "recovery")
    step("unreachable", "alert")
    assert events[-1]["live"] is None
    with process(args, directory, port, env=env):
        step("ready", "recovery")
        vote(port)
    inspect(db, 2)
    return dict(workers=workers, transitions=events)


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    digest = sha256(POLLS.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="briar-probes-") as tmp:
        trials = [check(Path(tmp) / str(n), n) for n in (0, 4)]
    assert sha256(POLLS.read_bytes()).hexdigest() == digest
    if args.report:
        with args.report.open("x") as stream:
            json.dump(dict(binary_sha256=digest, trials=trials), stream, indent=2)
            stream.write("\n")
    print("Both profiles distinguished missing data from a stopped service and recovered twice")


if __name__ == "__main__":
    main()
