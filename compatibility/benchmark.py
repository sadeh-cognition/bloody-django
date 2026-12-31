"""Polls loopback smoke benchmark with correctness checks. No external traffic."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import django

from compare import BLOOD, POLL, REFERENCE, TARGET, VOTE, request, serve


def measure(label, operation, total, workers):
    """Time one connection per request. Include reading the response in latency."""
    barrier = threading.Barrier(workers + 1, timeout=30)

    def worker(index):
        samples = []
        barrier.wait()
        for _ in range(index, total, workers):
            before = time.perf_counter_ns()
            operation()
            samples.append((time.perf_counter_ns() - before) / 1e6)
        return samples

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker, index) for index in range(workers)]
        start = time.perf_counter()
        barrier.wait()
        data = [ms for f in futures for ms in f.result()]
        elapsed = time.perf_counter() - start
    data.sort()
    result = {
        "workload": label,
        "requests": len(data),
        "seconds": elapsed,
        "requests_per_second": len(data) / elapsed,
        "median_ms": statistics.median(data),
        "p95_ms": data[math.ceil(0.95 * len(data)) - 1],
        "p99_ms": data[math.ceil(0.99 * len(data)) - 1],
    }
    print(
        f"  {label:<8} {result['requests_per_second']:>8.1f} req/s  "
        f"median {result['median_ms']:>7.2f} ms  p95 {result['p95_ms']:>7.2f} ms",
        flush=True,
    )
    return result


def trial(command, total, workers, warmup):
    with tempfile.TemporaryDirectory(prefix="briar-bench-") as directory:
        db = Path(directory) / "polls.sqlite3"
        for action in ["migrate", "seed"]:
            subprocess.run([*command, action, str(db)], check=True, timeout=60)
        with serve(command, db) as port:
            form = request(port, POLL)
            cookie = form.cookies["csrftoken"].value
            token = form.page.controls("hidden", "csrfmiddlewaretoken")[0]
            fields = {"choice": "13", "csrfmiddlewaretoken": token}

            def index():
                reply = request(port, "/polls/")
                if reply.status != 200 or "/polls/7/" not in reply.html:
                    raise RuntimeError("Incorrect index response")

            def detail():
                reply = request(port, POLL)
                if reply.status != 200 or "csrfmiddlewaretoken" not in reply.html:
                    raise RuntimeError("Incorrect detail response")

            def vote():
                reply = request(port, VOTE, cookie=cookie, fields=fields)
                if reply.status != 302 or reply.location != TARGET:
                    raise RuntimeError(f"Incorrect vote response ({reply.status})")

            rows = []
            for label, fn in [("index", index), ("detail", detail), ("vote", vote)]:
                for _ in range(warmup):
                    fn()
                rows.append(measure(label, fn, total, workers))
            totals = request(port, TARGET).page.counts()
            if totals != {"Yes": total + warmup, "No": 0}:
                raise RuntimeError(f"Unexpected totals after voting: {totals}")
            return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", type=Path, default=BLOOD)
    parser.add_argument(
        "--requests", type=int, default=100, help="Timed requests per workload in each round"
    )
    parser.add_argument("--workers", type=int, default=4, help="Concurrent clients")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--self-test", action="store_true", help="Exercise Django alone")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not 1 <= args.workers <= min(args.requests, 32):
        parser.error("Use 1–32 workers and at least one request per worker")
    if args.rounds < 1 or args.warmup < 0:
        parser.error("At least one round and nonnegative warmup required")
    report = {
        "python": platform.python_version(),
        "django": django.get_version(),
        "system": platform.system(),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "workers": args.workers,
        "requests": args.requests,
        "warmup": args.warmup,
        "trials": [],
    }
    apps = [("Django", REFERENCE)]
    if not args.self_test:
        if not args.blood.is_file():
            parser.error(f"Build the Blood app first. Missing executable {args.blood}")
        with args.blood.open("rb") as binary:
            report["blood_executable_sha256"] = hashlib.file_digest(binary, "sha256").hexdigest()
        apps.append(("Blood", [str(args.blood.resolve())]))
    for number in range(1, args.rounds + 1):
        for name, command in apps:
            print(f"Round {number}, {name} with {args.workers} clients", flush=True)
            rows = trial(command, args.requests, args.workers, args.warmup)
            report["trials"].append({"round": number, "app": name, "results": rows})
        apps.reverse()
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
