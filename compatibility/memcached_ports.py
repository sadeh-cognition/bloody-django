"""Verify the memcached overlay on isolated Unix sockets with a locked Django source."""
import argparse
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

import mariadb_ports
import platform_ports as platform

KIND = "memcached"
DRIVER = platform.ROOT / KIND / "replay.py"


def plan():
    labels = runpy.run_path(str(DRIVER))["LABELS"]
    entries, summary = platform.identify(KIND, set(labels), [Path(__file__).resolve(), DRIVER,
        Path(mariadb_ports.__file__).resolve(),
        *(source for source in sorted((platform.ROOT / "redis").glob("*.blood"))
          if not source.name.endswith("_tests.blood"))])
    if sorted(entries) != sorted(labels):
        raise ValueError(f"{KIND} replay scope differs from native suite")
    concrete = []
    for label in labels:
        if ".BaseMemcachedTests." in label:
            concrete.extend(label.replace("BaseMemcachedTests", cls)
                            for cls in ("PyLibMCCacheTests", "PyMemcacheCacheTests"))
        else:
            concrete.append(label)
    if len(set(concrete)) != 18 or len(concrete) != 18:
        raise ValueError("Unexpected concrete Memcached tests")
    summary.update(python_passed=len(concrete), reference_tests=sorted(concrete))
    return entries, summary


def audit():
    return platform.audit(KIND, plan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--debs", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-cache-") as tmp:
        work = Path(tmp)
        reports = args.reports or work / "reports"
        _, expected = plan()
        source = mariadb_ports.django_source(args.archive, work)
        command = [sys.executable, DRIVER, "--django", source, "--logs", reports]
        if args.debs:
            command.extend(["--debs", args.debs])
        subprocess.run(command, check=True)
        if (reports / "concrete.txt").read_text().splitlines() != expected["reference_tests"]:
            raise ValueError("Incorrect Memcached reference selection")
        platform.finish(plan, KIND, expected, reports)


if __name__ == "__main__":
    main()
