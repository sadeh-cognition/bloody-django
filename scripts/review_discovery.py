"""Identify the source context of open definitions without a normal test execution.

No credited port and no coverage denominator changes as a result of this audit.
"""
import argparse
import ast
from collections import Counter
import csv
import io
from pathlib import Path

from review_matches import REPORTS, load_sources

FIELDS = ("method", "source_context", "outer_function", "class", "decorators",
          "django_sqlite", "django_postgres", "upstream")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def contexts(data):
    tree = ast.parse(data)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    result = {}
    for node in ast.walk(tree):
        if not isinstance(node, FUNCTIONS) or not node.name.startswith("test"):
            continue
        chain = []
        current = node
        while current in parents:
            current = parents[current]
            chain.append(current)
        container = next((p for p in chain if isinstance(p, ast.ClassDef)), None)
        outer = next((p for p in chain if isinstance(p, FUNCTIONS)), None)
        decorators = [ast.get_source_segment(data.decode("utf-8"), d)
                      for p in (container, node) if p is not None for d in p.decorator_list]
        result[node.lineno] = (node.name, outer.name if outer else "",
                               container.name if container else "", decorators)
    return result


def classify(row, context):
    name, outer, cls, decorators = context
    if row["method"].split(".")[-1] != name:
        raise ValueError(f"Unexpected function at {row['upstream']}")
    if "expected failure" in (row["django_sqlite"], row["django_postgres"]):
        kind = "expected failure"
    elif outer:
        kind = "nested definition"
    elif row["area"] == "test_runner_apps":
        kind = "test runner fixture"
    elif "translation.override(None)" in decorators:
        kind = "translation decorator"
    elif row["area"] == "gis_tests":
        kind = "GIS"
    elif not cls:
        kind = "module-level function"
    else:
        kind = "other class member"
    return (row["method"], kind, outer, cls, " | ".join(" ".join(d.split()) for d in decorators),
            row["django_sqlite"], row["django_postgres"], row["upstream"])


def render(archive):
    with (REPORTS / "django-tests.csv").open(newline="", encoding="utf-8") as file:
        inventory = {row["source_name"]: row for row in csv.DictReader(file)}
    with (REPORTS / "combined-outstanding.csv").open(newline="", encoding="utf-8") as file:
        targets = [row for row in csv.DictReader(file)
                   if {"unobserved", "expected failure"} & {row["django_sqlite"], row["django_postgres"]}]
    files = {inventory[row["method"]]["file"] for row in targets}
    sources = load_sources(archive, files, contexts)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(FIELDS)
    counts = Counter()
    for row in targets:
        item = inventory[row["method"]]
        if item["upstream"] != row["upstream"] or item["area"] != row["area"]:
            raise ValueError(f"Unexpected inventory row {row['method']}")
        result = classify(row, sources[item["file"]][int(item["line"])])
        counts[result[1]] += 1
        writer.writerow(result)
    return out.getvalue(), counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    output, counts = render(args.archive)
    dest = REPORTS / "discovery.csv"
    if args.write:
        dest.write_text(output, encoding="utf-8", newline="")
    elif dest.read_text(encoding="utf-8") != output:
        raise SystemExit("Stale discovery review. Run with --write to regenerate")
    print(dict(counts))


if __name__ == "__main__":
    main()
