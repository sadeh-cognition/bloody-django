"""Replay each declared consumer. Record body entry separately from test success."""
import argparse
import ast
from collections import Counter
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_remaining import COMPAT, FACTORY, keyed, verify

sys.path.insert(0, str(COMPAT))
from expected_failures import extract
import gis_ports
import optional_ports as opt


def targets(root, methods):
    inventory = keyed(COMPAT / "reports/django-tests.csv", "source_name")
    nodes = {}
    locations = []
    for method in sorted(methods):
        item = inventory[method]
        path = root / item["file"]
        if path not in nodes:
            nodes[path] = {node.lineno: node for node in ast.walk(ast.parse(path.read_bytes()))
                           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        node = nodes[path][int(item["line"])]
        first = min([node.lineno] + [d.lineno for d in node.decorator_list])
        locations.append([item["file"], first, node.name, method])
    if len({tuple(row[:3]) for row in locations}) != len(methods):
        raise ValueError("Ambiguous helper location")
    return locations


def run(root, folder, profile, links):
    events = folder / f"{profile}-events.json"
    outcomes = folder / f"{profile}-outcomes.csv"
    parents = sorted({parent for consumers in links.values() for parent in consumers})
    env = {
        **os.environ, "BRIAR_CONSUMER_PROFILE": profile,
        "BRIAR_CONSUMER_TARGETS": json.dumps(targets(root, links)),
        "BRIAR_CONSUMER_EVENTS": str(events), "BRIAR_RUNTIME_CSV": str(outcomes),
        "PYTHONPATH": str(COMPAT),
    }
    subprocess.run([sys.executable, "-B", "tests/runtests.py", "--parallel", "1",
                    "--settings", "consumer_reference", *parents], cwd=root, env=env, check=True)
    with outcomes.open(encoding="utf-8", newline="") as stream:
        observed = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in csv.DictReader(stream))
    if observed != [(p, p, "passed") for p in parents]:
        raise ValueError(f"{profile} requires exactly the named consumers to pass")
    counts = Counter()
    recorded = json.loads(events.read_text())
    for method, parent, n in recorded["calls"]:
        if method not in links or parent and parent not in parents or n < 1:
            raise ValueError("Unexpected event")
        if parent and parent not in links[method]:
            raise ValueError(f"Unregistered consumer {parent} called {method}")
        counts[method, parent] += n
    for method, parent, n in recorded["constructed"]:
        if method in links and parent in links[method]:
            counts[method, parent, "created"] += n
    return counts


def report(links, counts):
    status = keyed(COMPAT / "reports/port-status.csv", "source_name")
    gis = gis_ports.audit()
    rows = []
    for method, parents in sorted(links.items()):
        for parent in parents:
            if method == FACTORY:
                path, line = gis[parent]
                source = f"gis/{path}"
            else:
                item = status[parent]
                source, line = "framework/" + item["native_file"], item["line"]
            rows.append([method, parent, counts[method, parent], counts[method, ""],
                         counts[method, parent, "created"] if method.startswith("test_runner_apps.") else "",
                         source, line])
    return rows


def paired_runner(root, workspace, folder):
    script = COMPAT.parent / "runnerchecks/reference.py"
    tests = root / "tests"
    env = {**os.environ, "PYTHONPATH": str(tests), "DJANGO_SETTINGS_MODULE": "test_sqlite"}
    values = json.loads(subprocess.check_output([sys.executable, "-B", script], cwd=tests, env=env))
    if set(values) != {"debug", "duration", "package", "missing", "Error", "Failure",
                       "ExpectedFailure", "UnexpectedSuccess"} or not all(values.values()):
        raise ValueError("Incomplete runner observations")
    (folder / "runner-reference.json").write_text(json.dumps(values, indent=2, sort_keys=True) + "\n")
    opt.prepare("runnerchecks", workspace)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1",
           **{"BRIAR_LOADER_" + key: value for key, value in values.items()}}
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=workspace, env=env, check=True)
    for mode in opt.ports.PRIMARY:
        with (folder / (mode + ".json")).open("xb") as stream:
            subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                           stdout=stream, cwd=workspace, env=env, check=True)
    opt.verify_native(folder, sorted([
        "briar.consumer nested package and missing test label",
        "briar.consumer durations for real and failed suite labels",
        "briar.consumer nested outcomes and failure totals",
    ]))


def replay(archive, folder):
    verify(archive)
    notes = keyed(COMPAT / "audits/remaining-review.csv")
    links = {name: row["parents"].split(" | ") for name, row in notes.items()
             if row["classification"] == "consumed definition"}
    folder.mkdir()
    with tempfile.TemporaryDirectory(prefix="briar-consumer-") as work:
        root = extract(archive, Path(work))
        counts = run(root, folder, "core", {k: v for k, v in links.items() if k != FACTORY})
        counts.update(run(root, folder, "gis", {FACTORY: links[FACTORY]}))
        paired_runner(root, Path(work) / "native", folder)
    rows = report(links, counts)
    with (folder / "helper-observations.csv").open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("helper", "parent", "entries_during_parent", "entries_outside_tests_for_helper",
                         "runner_cases_constructed_during_parent",
                         "parent_blood_file", "parent_blood_line"))
        writer.writerows(rows)
    entered = {row[0] for row in rows if row[2]}
    with (COMPAT / "audits/helper-observations.csv").open(encoding="utf-8", newline="") as stream:
        expected = list(csv.reader(stream))[1:]
    if [[str(cell) for cell in row] for row in rows] != expected:
        raise ValueError("Helper calls changed. Review the new helper-observations.csv")
    print(f"{len({r[1] for r in rows})} parents passed. {len(entered)} helper bodies entered during tests.")
    print(f"{len(links)} definitions remain outside passing-method credit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    args = parser.parse_args()
    replay(args.archive.resolve(), args.reports.resolve())
