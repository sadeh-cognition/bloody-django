"""Isolate Blood process-exit leaks without importing Briar or any dependencies."""

import argparse
from collections import Counter
import concurrent.futures
import csv
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PACKAGE = """Package {
    name: "poolprobe"
    version: "0.1.0"
    entry: "poolprobe.main"
}
"""
MAIN = """namespace poolprobe

pub fn main() -> u8 {
    provide { std.tasks.Tasks = std.tasks.PoolTasks } {
        for i in 0..3 {
            let answer = scope { let work = fork { i + 1 }; work.join_ok() }
            if answer != i+1 { return 1 }
        }
    }
    0
}
"""
LAYERS = {"inline": "std.tasks.Tasks.Deterministic", "pool": "std.tasks.PoolTasks"}


def build(root, name, layer):
    path = root / name
    path.mkdir()
    (path / "package.blood").write_text(PACKAGE)
    (path / "main.blood").write_text(MAIN.replace("std.tasks.PoolTasks", layer))
    binary = path / "probe"
    subprocess.run(["blood", "build", "--asan", "--symbols", "poolprobe.main", "-o", binary],
                   cwd=path, check=True)
    return binary


def symbols(binary, log):
    """Use only the binary we just built and its module-relative addresses."""
    addresses = re.findall(rb"/probe\+(0x[0-9a-fA-F]+)\)", log)
    if addresses and shutil.which("addr2line"):
        proc = subprocess.run(["addr2line", "-e", binary, "-ifp", *addresses[:128]],
                              capture_output=True, timeout=30)
        if proc.returncode == 0:
            return proc.stdout
    return b""


def run(root, attempts, jobs):
    root.mkdir(exist_ok=False)
    version = subprocess.check_output(["blood", "--version"], text=True).strip()
    binaries = {name: build(root, name, layer) for name, layer in LAYERS.items()}
    # Don't inherit suppressions, custom log destinations or exit codes.
    env = {**os.environ, "ASAN_OPTIONS": "detect_leaks=1", "LSAN_OPTIONS": "exitcode=23"}

    def launch(item):
        i, name = item
        binary = binaries[name]
        try:
            result = subprocess.run([binary], stdin=subprocess.DEVNULL, env=env, cwd=binary.parent,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
            status, log = result.returncode, result.stdout
        except subprocess.TimeoutExpired as error:
            status, log = "timeout", error.stdout or b""
        if status == 0 and not log:
            return i, name, status, "passed"
        prefix = root / f"{name}-{i}"
        prefix.with_suffix(".log").write_bytes(log)
        trace = symbols(binary, log)
        if trace:
            prefix.with_suffix(".stack").write_bytes(trace)
        return i, name, status, "leak" if b"LeakSanitizer: detected memory leaks" in log else "error"

    counts = {name: Counter() for name in LAYERS}
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool, \
            (root / "attempts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["attempt", "scheduler", "status", "result"])
        for row in pool.map(launch, ((i, name) for i in range(attempts) for name in LAYERS)):
            writer.writerow(row)
            counts[row[1]][row[3]] += 1
    summary = {"blood": version, "jobs": jobs, "attempts_per_scheduler": attempts, "results": counts}
    report = json.dumps(summary, indent=2)
    (root / "summary.json").write_text(report + "\n")
    print(report)
    return all(count["passed"] == attempts for count in counts.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for both builds and raw logs")
    parser.add_argument("--attempts", type=int, default=12000, help="processes per scheduler")
    parser.add_argument("--jobs", type=int, default=4, help="maximum concurrent processes")
    args = parser.parse_args()
    if not 1 <= args.attempts <= 100000 or not 1 <= args.jobs <= 32:
        parser.error("Use 1–100000 attempts and 1–32 jobs.")
    if sys.platform != "linux" or shutil.which("blood") is None:
        parser.error("Requires Linux with Blood installed.")
    if not run(args.output.resolve(), args.attempts, args.jobs):
        raise SystemExit("At least one process failed. Inspect summary.json and the raw logs.")


if __name__ == "__main__":
    main()
