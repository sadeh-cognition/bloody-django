"""Audit open definitions and their consumers without changing any parity credit."""
import argparse
import ast
from collections import Counter
import csv
from pathlib import Path
import sys

from review_matches import load_sources
from review_discovery import contexts, classify

COMPAT = Path(__file__).resolve().parents[1] / "compatibility"
FACTORY = "gis_tests.test_gis_tests_utils.test_mutation"
CONSUMER_PREFIX = "gis_tests.test_gis_tests_utils.FuncTestMixinTests."


def keyed(path, key="method"):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    index = {row[key]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError(f"Duplicate {key} in {path}")
    return index


def reason(note):
    """Classify evidence, never turn a skip, helper or expected failure into a pass."""
    if note["category"] == "Discovery":
        return "expected failure" if note["detail"] == "expected failure" else "consumed definition"
    if note["method"] == FACTORY:
        return "consumed definition"
    if note["category"] == "Skipped" and note["detail"].startswith("Unconditional "):
        return "unconditional skip"
    return "unresolved comparison"


def inspect_source(data):
    nodes = {n.lineno: n for n in ast.walk(ast.parse(data))
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return contexts(data), nodes


def check_skip(node, note):
    skips = [d for d in node.decorator_list if isinstance(d, ast.Call)
             and ast.unparse(d.func) in ("skip", "unittest.skip")]
    if (len(skips) != 1 or len(skips[0].args) != 1 or
            not isinstance(skips[0].args[0], ast.Constant) or
            skips[0].args[0].value != note["evidence"] or
            len(node.body) != 1 or not isinstance(node.body[0], ast.Pass)):
        raise ValueError(f"Review Django unconditional skip {note['method']}")


def check_source(archive, todo, review, discovery):
    inventory = keyed(COMPAT / "reports/django-tests.csv", "source_name")
    files = {inventory[method]["file"] for method in todo}
    sources = load_sources(archive, files, inspect_source)
    for method, row in todo.items():
        note, item = review[method], inventory[method]
        scope, nodes = sources[item["file"]]
        line = int(item["line"])
        node = nodes[line]
        if (row["upstream"] != item["upstream"] or row["area"] != item["area"]
                or node.name != method.split(".")[-1]):
            raise ValueError(f"Different source definition for {method}")
        if method in discovery:
            if classify(row, scope[line]) != tuple(discovery[method].values()):
                raise ValueError(f"Stale discovery context for {method}")
        if reason(note) == "expected failure":
            if not any(ast.unparse(d) in ("expectedFailure", "unittest.expectedFailure")
                       for d in node.decorator_list):
                raise ValueError(f"Missing expectedFailure decorator for {method}")
        if reason(note) == "unconditional skip":
            check_skip(node, note)
        if method == FACTORY:
            decorated = {CONSUMER_PREFIX + name for name, _, cls, decorators in scope.values()
                         if cls == "FuncTestMixinTests" and any(d.startswith("test_mutation(") for d in decorators)}
            if len(decorated) != 5 or decorated != set(note["parents"].split(" | ")):
                raise ValueError("GIS mutation factory consumers differ from pinned Django")


def check_observations(rows, review, status, gis):
    expected = {(name, parent) for name, note in review.items() if reason(note) == "consumed definition"
                for parent in note["parents"].split(" | ")}
    seen = set()
    for row in rows:
        key = name, parent = row["helper"], row["parent"]
        if key in seen or key not in expected:
            raise ValueError(f"Unexpected helper observation {key}")
        seen.add(key)
        if name == FACTORY:
            file, line = gis[parent]
            source = f"gis/{file}"
        else:
            source, line = "framework/" + status[parent]["native_file"], status[parent]["line"]
        if (row["parent_blood_file"], row["parent_blood_line"]) != (source, str(line)):
            raise ValueError(f"Stale Blood location for {parent}")
        entered = int(row["entries_during_parent"])
        outside = int(row["entries_outside_tests_for_helper"])
        constructed = row["runner_cases_constructed_during_parent"]
        if entered < 0 or outside != (len(review[name]["parents"].split(" | ")) if name == FACTORY else 0):
            raise ValueError(f"Unexpected call count for {key}")
        if name.startswith("test_runner_apps."):
            if int(constructed) < 1:
                raise ValueError(f"Missing runner fixture {key}")
        elif constructed:
            raise ValueError(f"Unexpected runner fixture {key}")
    if expected != seen:
        raise ValueError(f"Missing helper observations {sorted(expected - seen)[:3]}")


def verify(archive=None):
    todo = keyed(COMPAT / "reports/combined-outstanding.csv")
    review = keyed(COMPAT / "audits/remaining-review.csv")
    discovery = keyed(COMPAT / "reports/discovery.csv")
    status = keyed(COMPAT / "reports/port-status.csv", "source_name")
    if todo.keys() != review.keys():
        raise ValueError(f"Update remaining-review.csv for {sorted(todo.keys() ^ review.keys())}")
    expected = {name for name, row in todo.items()
                if {"unobserved", "expected failure"} & {row["django_sqlite"], row["django_postgres"]}}
    if expected != discovery.keys():
        raise ValueError("Discovery review is stale")
    gis = {}
    if FACTORY in todo:
        sys.path.insert(0, str(COMPAT))
        import gis_ports
        gis = gis_ports.audit()
    for method, original in todo.items():
        note = review[method]
        for field in ("evidence", "constraint", "detail", "recheck", "reviewer"):
            if not note[field].strip():
                raise ValueError(f"Missing {field} for {method}")
        for field in ("sqlite", "postgres"):
            if note[field] != original["django_" + field]:
                raise ValueError(f"Stale {field} comparison for {method}")
        if note["upstream"] != original["upstream"]:
            raise ValueError(f"Stale upstream pointer for {method}")
        if method in discovery:
            context = discovery[method]["source_context"]
            group = "GIS" if context == "GIS" else "Discovery"
            if group == "Discovery" and context != note["detail"]:
                raise ValueError(f"Stale source classification for {method}")
        elif note["sqlite"] == note["postgres"] == "skipped":
            group = "Skipped"
        elif note["sqlite"] == note["postgres"] == "passed":
            group = "Runtime"
        else:
            raise ValueError(f"Review database outcomes for {method}")
        if note["category"] != group or note["classification"] != reason(note):
            raise ValueError(f"Stale classification for {method}")
        parents = note["parents"].split(" | ") if note["parents"] else []
        if (bool(parents) != (reason(note) == "consumed definition")
                or len(parents) != len(set(parents)) or method in parents):
            raise ValueError(f"Check consuming tests for {method}")
        if method == FACTORY:
            if set(parents) != {name for name in gis if name.startswith(CONSUMER_PREFIX)}:
                raise ValueError("Missing or unverified GIS consumer")
            continue
        for name in parents:
            parent = status.get(name, {})
            if (parent.get("status") != "ported" or name in todo or
                    any(parent.get(field) != "pass" for field in ("release", "asan", "python"))):
                raise ValueError(f"Missing or unverified parent {name} for {method}")
    with (COMPAT / "audits/helper-observations.csv").open(newline="", encoding="utf-8") as stream:
        check_observations(csv.DictReader(stream), review, status, gis)
    if archive:
        check_source(archive, todo, review, discovery)
    return len(todo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Verify declarations and skip decorators in pinned Django")
    args = parser.parse_args()
    count = verify(args.archive)
    notes = keyed(COMPAT / "audits/remaining-review.csv")
    print(f"Checked evidence for {count} open definitions. No additional credit.")
    for label, amount in sorted(Counter(map(reason, notes.values())).items()):
        print(f"  {label}  {amount}")
