"""Verify Linux and SQLite evidence for a specific Polls executable and rollback pair."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re

import build_worker_candidate as builder
import package


def require(condition, label):
    if not condition:
        raise ValueError(f"Unverified local qualification result for {label}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(root, name):
    return json.loads((root / (name + ".json")).read_bytes())


def check_operations(health, supervisor, rollback, binary, previous):
    require(health["binary_sha256"] == supervisor["binary_sha256"] == rollback["candidate_sha256"] == binary,
            "executable identity")
    require(previous != binary and re.fullmatch("[0-9a-f]{64}", previous) and
            rollback["previous_sha256"] == previous, "rollback pair")
    require(supervisor["restarts"] == 1 and supervisor["manager"] == "systemd --user" and
            supervisor["votes"] == 2 and supervisor["restart_readiness_and_integrity"] == "passed" and
            math.isfinite(supervisor["recovery_seconds"]) and supervisor["recovery_seconds"] > 0, "supervisor")
    for result in (health, rollback):
        require([row["workers"] for row in result["trials"]] == [0, 4], "worker coverage")
    expected = [("ready", 200, 200, "initial"), ("not_ready", 200, 503, "alert"),
                ("ready", 200, 200, "recovery"), ("unreachable", None, None, "alert"),
                ("ready", 200, 200, "recovery")]
    for row in health["trials"]:
        events = row["transitions"]
        require([(e["state"], e["live"], e["ready"], e["event"]) for e in events] == expected, "health")
        require([e["previous"] for e in events] == [None] + [e["state"] for e in events[:-1]], "health ordering")
    for row in rollback["trials"]:
        require(row["votes_after_each_switch"] == [1, 2, 3, 4] and row["persisted"] == row["acknowledged"] == 4,
                "persisted votes after rollback")


def verify(workspace, operational, previous, patched=None):
    binary = digest(workspace / "framework/polls")
    source = builder.ports.evidence_hash(workspace / "framework")
    require(builder.ports.evidence_hash() == source, "current framework")
    reports = workspace / "compatibility/reports"
    if patched:
        receipt, store = builder.validate_store(patched / "runtime")
        metadata = read(patched, "candidate")
        require(metadata == dict(runtime=receipt, store_sha256=store, source_sha256=source, binary_sha256=binary)
                and binary == digest(patched / "polls"), "patched worker")
    package.check_comparisons(reports, binary, source)
    workload = read(reports, "load")
    package.check_workload(workload, binary)
    require(workload["seconds"] >= 120, "two-minute load")
    package.check_recovery(read(operational, "recovery"), binary)
    check_operations(read(operational, "health_events"), read(operational, "supervision"),
                     read(operational, "rollback"), binary, previous)
    return dict(profile="Linux SQLite", binary_sha256=binary, previous_sha256=previous, source_sha256=source,
                isolated_patch=bool(patched), workers=[0, 4], total=workload["total"], seconds=workload["seconds"],
                p95_ms=workload["p95_ms"], p99_ms=workload["p99_ms"], external_approval="pending")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path, help="Checkout containing the tested framework/polls and HTTP reports")
    parser.add_argument("operational", type=Path, help="Directory containing recovery, health_events, supervision and rollback JSON")
    parser.add_argument("--previous-sha256", required=True, help="Independently recorded digest of the rollback build")
    parser.add_argument("--patched", type=Path, help="Separate build_worker_candidate.py output directory")
    args = parser.parse_args()
    print(json.dumps(verify(args.workspace, args.operational, args.previous_sha256, args.patched), indent=2))
