"""Join a full Django SQLite run to the audited static port inventory."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys

import port_report
from port_status import FILES, runnable

OUTCOMES = {"passed", "expected failure", "skipped", "fixture skipped"}


def read_runtime(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["runtime_name", "defining_method", "python"]:
            raise ValueError("Unexpected Django execution inventory columns")
        records = list(reader)
    if not records or any(r["python"] not in OUTCOMES or not r["runtime_name"] for r in records):
        raise ValueError("Invalid or empty Django execution inventory")
    return records


def aggregate(records, methods):
    """Count definitions once. Subclasses, backends and repeat runs are observations."""
    observations = defaultdict(Counter)
    examples = {}
    unmatched = Counter()
    for case in records:
        name = case["defining_method"]
        state = case["python"]
        if state == "fixture skipped" or name not in methods:
            unmatched[state] += 1
            continue
        observations[name][state] += 1
        if state == "passed":
            examples.setdefault(name, case["runtime_name"])

    areas = defaultdict(Counter)
    missing = []
    for name, row in methods.items():
        area = areas[row["area"]]
        area["source"] += 1
        counts = observations[name]
        if counts["passed"]:
            area["passed"] += 1
            if row["status"] == "ported":
                area["ported"] += 1
            else:
                area["outstanding"] += 1
                missing.append((name, row["status"], examples[name], row["upstream"]))
        elif counts["expected failure"]:
            area["expected_only"] += 1
        elif counts["skipped"]:
            area["skipped_only"] += 1
        else:
            area["unobserved"] += 1
    return areas, unmatched, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=FILES / "django-runtime.csv")
    parser.add_argument("--area", help="Limit source statistics or outstanding methods to a test area")
    parser.add_argument("--missing", action="store_true", help="Print TSV with a passing Python example for each missing port")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--csv", type=Path, help="Write the per-area method summary")
    output.add_argument("--check", action="store_true", help="Check the recorded SQLite inventory and area summary")
    args = parser.parse_args()
    port_report.audit()
    with (FILES / "django-tests.csv").open(encoding="utf-8", newline="") as stream:
        methods = {row["source_name"]: row for row in csv.DictReader(stream)}
    with (FILES / "port-status.csv").open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            methods[record["source_name"]]["status"] = record["status"]
    observations = read_runtime(args.runtime)
    areas, unmatched, missing = aggregate(observations, methods)
    if args.area and args.area not in areas:
        parser.error("Unknown Django source area")
    columns = ["source", "passed", "ported", "outstanding", "expected_only", "skipped_only", "unobserved"]
    table = [["area", *columns]]
    table.extend([name, *(str(counts[k]) for k in columns)] for name, counts in sorted(areas.items()))
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows(table)
    passed = {(row["runtime_name"], row["defining_method"]) for row in observations if row["python"] == "passed"}
    absent = [name for name, row in methods.items() if row["status"] == "ported" and (runnable(name), name) not in passed]
    if args.check:
        if absent:
            raise ValueError(f"Named ports missing a passing label in this SQLite run: {absent[:5]}")
        with (FILES / "runtime-areas.csv").open("r", encoding="utf-8", newline="") as stream:
            if list(csv.reader(stream)) != table:
                raise ValueError("Stale SQLite reference summary. Regenerate runtime-areas.csv")
        keys = [r["runtime_name"] for r in observations if r["python"] != "fixture skipped"]
        if len(set(keys)) != len(keys) or len(keys) != 18205:
            raise ValueError("Unexpected Django 5.2.20 SQLite case count or duplicate label")
        if set(unmatched) - {"fixture skipped"}:
            raise ValueError("Methods in the SQLite run are missing from the source inventory")
    if args.missing:
        write = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        write.writerow(["source", "status", "example_label", "source_url"])
        for row in missing:
            if not args.area or methods[row[0]]["area"] == args.area:
                write.writerow(row)
        return
    if not args.area:
        results = Counter(item["python"] for item in observations)
        print(f"SQLite reference outcomes {dict(results)}")
        print(f"Fixture skips and observations outside the inventory {dict(unmatched)}")
        print(f"Named ports missing an exact passing Python label in this run {len(absent)}")
    counts = areas[args.area] if args.area else sum(areas.values(), Counter())
    print(f"{counts['source']} definitions, {counts['passed']} passed in at least one Python class, "
          f"{counts['ported']} of those ported, {counts['outstanding']} of those still outstanding")
    print(f"{counts['expected_only']} expected failures without a pass, {counts['skipped_only']} skipped only, "
          f"{counts['unobserved']} without a matched observation")
    print("Runtime discovery does not determine applicability. No methods are exempted from the strict port audit.")


if __name__ == "__main__":
    main()
