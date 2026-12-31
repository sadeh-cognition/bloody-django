"""Bounded mixed workload against a new local Polls process and private data."""
import argparse
from collections import Counter, defaultdict
import concurrent.futures
import contextlib
import hashlib
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

from check_apps import POLLS, command, serve, send


def summarize(samples):
    ordered = sorted(samples)
    return {
        "median_ms": round(ordered[len(ordered)//2], 2),
        "p95_ms": round(ordered[int(len(ordered)*.95)], 2),
        "p99_ms": round(ordered[int(len(ordered)*.99)], 2),
    }


def workload(port, index, stop_at):
    headers, page = send(port, "/polls/7/")
    secret = SimpleCookie(headers["Set-Cookie"])["csrftoken"].value
    token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', page)[1]
    answers = {"choice": "13", "csrfmiddlewaretoken": token}
    counts = Counter()
    timings = defaultdict(list)
    iteration = index
    while time.monotonic() < stop_at:
        group = iteration % 8
        iteration += 1
        started = time.monotonic_ns()
        if group == 0:
            hdrs, _ = send(port, "/polls/7/vote/", 302, answers, Cookie="csrftoken=" + secret)
            assert hdrs["Location"] == "/polls/7/results/"
            operation = "writes"
        elif group == 1:
            send(port, "/polls/7/vote/", 403, {"choice": "13"})
            operation = "denied"
        elif group == 2:
            assert "Coffee &amp;" in send(port, "/polls/7/results/")[1]
            operation = "results"
        elif group == 3:
            assert "color" in send(port, "/static/site.css")[1]
            operation = "static"
        elif group == 4:
            assert "csrfmiddlewaretoken" in send(port, "/polls/7/")[1]
            operation = "forms"
        else:
            assert "/polls/7/" in send(port, "/polls/")[1]
            operation = "lists"
        counts[operation] += 1
        timings[operation].append((time.monotonic_ns() - started) / 1e6)
        time.sleep(0.01)
    return counts, timings


def resource_snapshot(pid):
    """Observe the server only, excluding the workload driver and database verifier."""
    root = Path("/proc") / str(pid)
    status = {}
    for line in (root / "status").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"VmRSS", "VmHWM", "Threads"}:
            status[key] = int(value.split()[0])
    return {"rss_kib": status["VmRSS"], "peak_rss_kib": status["VmHWM"],
            "threads": status["Threads"], "open_fds": len(list((root / "fd").iterdir()))}


def check(duration, clients):
    os.environ["BRIAR_WORKERS"] = "4"
    binary_hash = hashlib.sha256(POLLS.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="briar-load-") as root:
        db = Path(root) / "load.db"
        command(POLLS, "migrate", db)
        command(POLLS, "seed", db)
        counts = Counter()
        timings = defaultdict(list)
        with serve(POLLS, db, include_pid=True) as (port, pid):
            baseline = resource_snapshot(pid)
            observations = [baseline]
            start = time.monotonic()
            with concurrent.futures.ThreadPoolExecutor(max_workers=clients) as pool:
                tasks = [pool.submit(workload, port, i, start + duration) for i in range(clients)]
                pending = set(tasks)
                while pending:
                    _, pending = concurrent.futures.wait(pending, timeout=1)
                    observations.append(resource_snapshot(pid))
                for task in tasks:
                    own_counts, own_times = task.result()
                    counts.update(own_counts)
                    for name, samples in own_times.items():
                        timings[name].extend(samples)
            elapsed = time.monotonic() - start
            after = resource_snapshot(pid)
            observations.append(after)
        assert set(counts) == {"writes", "denied", "results", "static", "forms", "lists"}
        assert min(counts.values()) > 0
        with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
            assert conn.execute("pragma integrity_check").fetchall() == [("ok",)]
            assert conn.execute("pragma foreign_key_check").fetchall() == []
            persisted = conn.execute("SELECT id,votes FROM polls_choice WHERE votes<>0").fetchall()
            assert persisted == [(13, counts["writes"])]
        with serve(POLLS, db) as port:
            results = send(port, "/polls/7/results/")[1]
            assert f'Yes — {counts["writes"]} vote' in results
        samples = [duration_ms for values in timings.values() for duration_ms in values]
        assert counts == {name: len(values) for name, values in timings.items()}
        latency = {name: summarize(values) for name, values in sorted(timings.items())}
        assert hashlib.sha256(POLLS.read_bytes()).hexdigest() == binary_hash
        return dict(binary_sha256=binary_hash, workers=4, clients=clients, seconds=round(elapsed, 2),
                    counts=counts, total=len(samples), **summarize(samples), latency_by_operation=latency,
                    persisted_votes=persisted[0][1], requested_seconds=duration,
                    resources={"before": baseline, "after": after, "samples": len(observations),
                               "max": {k: max(x[k] for x in observations) for k in baseline}},
                    restart_and_integrity="passed")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--clients", type=int, default=6)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not 1 <= args.clients <= 16 or not 5 <= args.seconds <= 1800:
        parser.error("Use 1–16 clients for 5–1800 seconds")
    output = json.dumps(check(args.seconds, args.clients), indent=2) + "\n"
    if args.report:
        args.report.write_text(output)
    print(output)
