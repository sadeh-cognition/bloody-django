"""Trace the 817 SQL-screened definitions from the original, hash-pinned Django source."""
import argparse
import ast
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from check_query_depth import temporary_postgres

ROOT = Path(__file__).resolve().parents[1]
COMPAT = ROOT / "compatibility"
AUDIT = COMPAT / "audits"
FROZEN = AUDIT / "sql-fbf0b09.csv"
SHA = "6d73f059f12575e8471ab024b701de3abea64b52600164d958fe5821cdc9141d"
sys.path.insert(0, str(COMPAT))
from expected_failures import extract
from port_status import runnable


def baseline():
    raw = FROZEN.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("SQL review baseline differs from fbf0b09")
    rows = list(csv.DictReader(io.StringIO(raw.decode())))
    if (len(rows) != 817 or len({r["method"] for r in rows}) != 817 or
            any(r["pattern"] != "direct SQL with basic helpers" for r in rows)):
        raise ValueError("Invalid SQL cohort")
    return {r["method"]: r for r in rows}


def source_map(root):
    selected = baseline()
    cache = {}
    locations = {}
    with (COMPAT / "reports/django-tests.csv").open(newline="", encoding="utf-8") as file:
        for record in csv.DictReader(file):
            name = record["source_name"]
            if name not in selected:
                continue
            path = record["file"]
            if path not in cache:
                nodes = ast.walk(ast.parse((root / path).read_bytes()))
                cache[path] = {node.lineno: node for node in nodes
                               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
            node = cache[path][int(record["line"])]
            if not name.endswith("." + node.name) or selected[name]["upstream"] != record["upstream"]:
                raise ValueError(name)
            line = min([node.lineno] + [d.lineno for d in node.decorator_list])
            locations[name] = (path, line, node.name)
    if locations.keys() != selected.keys():
        raise ValueError("Missing Django definitions")
    return locations


def validate(targets, outcomes, events):
    expected = sorted((runnable(name), name, "passed") for name in targets)
    observed = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in outcomes)
    if observed != expected or set(events) != set(targets):
        raise ValueError("Incomplete or unexpected Django executions")
    for name, row in events.items():
        if row["entries"] != 1 or type(row["statements"]) != int or row["statements"] < 0:
            raise ValueError(f"Unverified test body for {name}: {row['entries']} entries")
        if not isinstance(row["calls"], dict) or any(type(n) != int or n <= 0 for n in row["calls"].values()):
            raise ValueError(f"Invalid ORM trace for {name}")


MEMBERSHIP = "queries.tests.ConditionalTests.test_in_list_limit"


def run(archive, folder, postgres=None):
    folder.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="briar-sql-") as work:
        root = extract(archive, Path(work))
        targets = source_map(root)
        if postgres:
            targets = {MEMBERSHIP: targets[MEMBERSHIP]}
        (folder / "targets.json").write_text(json.dumps(targets, indent=2, sort_keys=True) + "\n")
        env = dict(os.environ, PYTHONPATH=str(COMPAT), BRIAR_SQL_SOURCE=str(folder / "targets.json"),
                   BRIAR_SQL_EVENTS=str(folder / "events.json"), BRIAR_RUNTIME_CSV=str(folder / "outcomes.csv"))
        env["BRIAR_SQL_PROFILE"] = "sqlite"
        if postgres:
            env.update(BRIAR_SQL_PROFILE="membership-postgres", BRIAR_REFERENCE_PORT=str(postgres.port),
                       BRIAR_REFERENCE_PASSWORD=postgres.password)
        with (folder / "django.log").open("xb") as log:
            subprocess.run([sys.executable, "-B", "tests/runtests.py", "--parallel", "1",
                            "--settings", "sql_reference", *sorted(map(runnable, targets))],
                           cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    events = json.loads((folder / "events.json").read_bytes())
    with (folder / "outcomes.csv").open(newline="", encoding="utf-8") as stream:
        validate(targets, csv.DictReader(stream), events)
    if postgres:
        calls = events[MEMBERSHIP]["calls"]
        if calls.get("QuerySet.bulk_create") != 1 or calls.get("QuerySet.count") != 4:
            raise ValueError("Membership reference did not execute all four boundaries")
    with (folder / "sql-reference.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["method", "django", "cursor_calls", "observed_calls", "upstream"])
        for method, row in baseline().items():
            if method not in targets:
                continue
            info = events[method]
            calls = " ".join(f"{key}={n}" for key, n in sorted(info["calls"].items())
                             if not key.startswith(("Query.", "JoinPromoter.", "BaseManager."))
                             and key not in {"QuerySet.db", "QuerySet.query"})
            writer.writerow([method, "passed", info["statements"], calls, row["upstream"]])
    print(f"{len(events)} original Django bodies entered and passed. No Blood credit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    parser.add_argument("--membership-postgres", type=int, choices=(16, 17))
    args = parser.parse_args()
    if args.membership_postgres:
        with temporary_postgres(args.membership_postgres) as pg:
            run(args.archive.resolve(), args.reports.resolve(), urlsplit(pg["BRIAR_PG_TEST_URL"]))
    else:
        run(args.archive.resolve(), args.reports.resolve())
