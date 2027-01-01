"""Recheck concrete Django cases that both database inventories skipped.

This is a supplementary Python probe. It does not award Blood coverage or
modify the inventories. Run it with the dependency set you want to measure.
"""

import argparse
import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "compatibility" / "reports"


def selected(open_rows, runtime):
    targets = {row["method"]: row["upstream"] for row in open_rows
               if row["django_sqlite"] == row["django_postgres"] == "skipped"}
    cases = {}
    for row in runtime:
        name = row["defining_method"]
        if name not in targets:
            continue
        label = row["runtime_name"]
        if row["python"] != "skipped" or label in cases:
            raise ValueError(f"Inconsistent SQLite observation for {label}")
        cases[label] = name
    if not cases or set(cases.values()) != set(targets):
        raise ValueError("Missing concrete Django cases")
    return cases, targets


def reconcile(cases, results, reasons):
    actual = {}
    for row in results:
        label = row["runtime_name"]
        if label not in cases or label in actual or cases[label] != row["defining_method"]:
            raise ValueError(f"Unexpected Django result for {label}")
        if row["python"] not in ("passed", "skipped", "expected failure"):
            raise ValueError(f"Unexpected Django outcome for {label}")
        actual[label] = (row["python"], [])
    if actual.keys() != cases.keys():
        raise ValueError("Missing Django results")
    for label, method, reason in reasons:
        if cases.get(label) != method or actual[label][0] != "skipped" or not reason:
            raise ValueError(f"Unexpected skip reason for {label}")
        actual[label][1].append(reason)
    for label, (outcome, details) in actual.items():
        if outcome == "skipped" and not details:
            raise ValueError(f"Missing skip reason for {label}")
    return actual


def review(baseline, extended, runtime, remaining):
    """Match the historical pair to concrete executions, keeping only still-open definitions."""
    targets = {r["method"]: r["upstream"] for r in baseline}
    previous = [{"method": method, "upstream": link, "django_sqlite": "skipped",
                 "django_postgres": "skipped"} for method, link in targets.items()]
    cases, _ = selected(previous, runtime)
    by_name = {}
    for kind, rows in (("baseline", baseline), ("extended", extended)):
        indexed = {r["runtime_name"]: r for r in rows}
        if len(indexed) != len(rows) or indexed.keys() != cases.keys():
            raise ValueError(f"Incomplete or duplicated {kind} replay")
        for label, item in indexed.items():
            name = cases[label]
            if item["method"] != name or targets[name] != item["upstream"]:
                raise ValueError(f"Different method or link for {label}")
            status = item["replay"]
            if ((kind == "baseline" and status != "skipped")
                    or status not in ("passed", "skipped", "expected failure")
                    or (status == "skipped") != bool(item["reason"])):
                raise ValueError(f"Invalid {kind} outcome for {label}")
            observed = by_name.setdefault(name, {"baseline": set(), "extended": set(), "statuses": set()})
            if item["reason"]:
                observed[kind].add(item["reason"])
            if kind == "extended":
                observed["statuses"].add(status)
                if item.get("environment"):
                    observed["extended"].add(item["environment"])
    current = {}
    for target in remaining:
        name = target["method"]
        if name not in by_name or not (target["django_sqlite"] == target["django_postgres"] == "skipped"):
            continue
        if target["upstream"] != targets[name]:
            raise ValueError(f"Recheck belongs to a different Django source for {name}")
        observed = by_name[name]
        outcome = next(s for s in ("passed", "expected failure", "skipped") if s in observed["statuses"])
        current[name] = (outcome, " | ".join(sorted(observed["baseline"])),
                         " | ".join(sorted(observed["extended"])))
    return current


def supplement(extended, results, environment, reason=None):
    """Apply a disjoint passing subset only to cases still skipped by the dependency run."""
    available = {r["runtime_name"]: r["method"] for r in extended
                 if r["replay"] == "skipped" and (reason is None or r["reason"] == reason)}
    received = {r["runtime_name"] for r in results}
    if not received or (reason is not None and received != available.keys()):
        raise ValueError(f"Missing or unexpected cases from {environment}")
    cases = {label: name for label, name in available.items() if label in received}
    reconcile(cases, results, [])
    if any(row["python"] != "passed" for row in results):
        raise ValueError(f"Expected a pass for each case in {environment}")
    return [dict(row, replay="passed", reason="", environment=environment)
            if row["runtime_name"] in received else row for row in extended]


def run(archive, work, labels):
    import django

    lock = tomllib.loads((ROOT / "compatibility/uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    if django.get_version() != package["version"]:
        raise ValueError("Installed Django version differs from uv.lock")
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != package["sdist"]["hash"]:
            raise ValueError("The Django archive does not match uv.lock")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as source:
            source.extractall(work, filter="data")
    root = work / f'django-{package["version"]}'
    data = work / "results.csv"
    details = work / "reasons.json"
    env = {
        **os.environ,
        "BRIAR_RUNTIME_CSV": str(data),
        "BRIAR_REASONS": str(details),
        "PYTHONPATH": os.pathsep.join(map(str, (ROOT / "scripts", ROOT / "compatibility"))),
    }
    subprocess.run([sys.executable, "-B", "tests/runtests.py", "--parallel", "1",
                    "--settings", "replay_settings", *labels], cwd=root, env=env, check=True)
    with data.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream)), json.loads(details.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new file for the replay")
    with (REPORTS / "combined-outstanding.csv").open(encoding="utf-8", newline="") as backlog, \
            (REPORTS / "django-runtime.csv").open(encoding="utf-8", newline="") as inventory:
        cases, targets = selected(csv.DictReader(backlog), csv.DictReader(inventory))
    with tempfile.TemporaryDirectory(prefix="briar-skips-") as directory:
        actual = reconcile(cases, *run(args.archive, Path(directory), sorted(cases)))
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["method", "runtime_name", "replay", "reason", "upstream"])
        for label, name in sorted(cases.items(), key=lambda item: (item[1], item[0])):
            outcome, details = actual[label]
            writer.writerow([name, label, outcome, " | ".join(details), targets[name]])
    print("Concrete cases", dict(Counter(status for status, _ in actual.values())))
    confirmed = {cases[label] for label, (outcome, _) in actual.items() if outcome == "passed"}
    print(f"{len(confirmed)} of {len(targets)} distinct Django methods passed at least once.")
    print("These methods remain open in Blood.")


if __name__ == "__main__":
    main()
