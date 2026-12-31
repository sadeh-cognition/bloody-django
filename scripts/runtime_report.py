"""Join Django execution inventories to the audited static port inventory."""
import argparse
import csv
import hashlib
import io
import sys
from collections import Counter, defaultdict
from pathlib import Path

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


def restore_postgres(rows, changes, expected_digest):
    """Reconstruct the full sorted PostgreSQL CSV from the changed outcomes."""
    by_label = {row["runtime_name"]: row for row in rows}
    if len(by_label) != len(rows):
        raise ValueError("Duplicate reference label")
    seen = set()
    for change in changes:
        label = change["runtime_name"]
        original = by_label.get(label)
        if (label in seen or original is None or original["defining_method"] != change["defining_method"]
                or original["python"] == change["python"]):
            raise ValueError(f"Invalid PostgreSQL outcome change for {label}")
        by_label[label] = change
        seen.add(label)
    serialized = io.StringIO(newline="")
    writer = csv.DictWriter(serialized, ["runtime_name", "defining_method", "python"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(by_label.values())
    if hashlib.sha256(serialized.getvalue().encode()).hexdigest() != expected_digest:
        raise ValueError("Reconstructed PostgreSQL results differ from the original full run")
    return list(by_label.values())


def postgres_baseline(sqlite_rows):
    return restore_postgres(
        sqlite_rows, read_runtime(FILES / "postgres-changes.csv"),
        "65ecbd7ce073d6787425be2ec6cf4a6fa4affdf912a7c2679c8cd39cd05d445e",
    )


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


def additional_passes(primary, others):
    """Select one concrete label for each additional passing source definition."""
    existing = {row["defining_method"] for row in primary if row["python"] == "passed"}
    labels = {}
    for batch in others:
        for case in batch:
            key = case["defining_method"]
            if case["python"] == "passed" and key and key not in existing:
                labels[key] = min(labels.get(key, case["runtime_name"]), case["runtime_name"])
    return labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=FILES / "django-runtime.csv")
    parser.add_argument("--additional-runtime", type=Path, action="append", default=[],
                        help="Also include cases observed on another backend (repeatable)")
    parser.add_argument("--with-postgres", action="store_true",
                        help="Include the recorded PostgreSQL observations alongside SQLite")
    parser.add_argument("--additional-only", action="store_true",
                        help="With --missing, show methods that pass only in an additional inventory")
    parser.add_argument("--area", help="Limit source statistics or outstanding methods to a test area")
    parser.add_argument("--missing", action="store_true", help="Print TSV with a passing Python example for each missing port")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--csv", type=Path, help="Write the per-area method summary")
    output.add_argument("--check", action="store_true", help="Verify both recorded inventories and the SQLite area summary")
    args = parser.parse_args()
    if args.additional_only and not ((args.additional_runtime or args.with_postgres) and args.missing):
        parser.error("--additional-only requires an extra backend and --missing")
    baseline = FILES / "django-runtime.csv"
    paths = [args.runtime, *args.additional_runtime]
    if len({path.resolve() for path in paths}) != len(paths):
        parser.error("Pass each runtime inventory only once")
    if args.check and (len(paths) != 1 or args.runtime.resolve() != baseline.resolve()):
        parser.error("--check uses only the committed SQLite inventory")
    if args.with_postgres and (args.check or args.additional_runtime or args.runtime.resolve() != baseline.resolve()):
        parser.error("--with-postgres combines only the two recorded baselines")
    port_report.audit()
    with (FILES / "django-tests.csv").open(encoding="utf-8", newline="") as stream:
        methods = {row["source_name"]: row for row in csv.DictReader(stream)}
    with (FILES / "port-status.csv").open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            methods[record["source_name"]]["status"] = record["status"]
    batches = [read_runtime(path) for path in paths]
    if args.with_postgres:
        batches.append(postgres_baseline(batches[0]))
    observations = [case for batch in batches for case in batch]
    extra = additional_passes(batches[0], batches[1:])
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
        sqlite_digest = hashlib.sha256(baseline.read_bytes()).hexdigest()
        if sqlite_digest != "ed2be15cf7ae72eb8287d9df4fb9a1876845b6f462bda3f8026bc97248c90c73":
            raise ValueError("SQLite inventory differs from the original full run")
        postgres_baseline(observations)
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
            if args.area and methods[row[0]]["area"] != args.area:
                continue
            if args.additional_only:
                if row[0] in extra:
                    write.writerow([row[0], row[1], extra[row[0]], row[3]])
            else:
                write.writerow(row)
        return
    if not args.area:
        results = Counter(item["python"] for item in observations)
        scope = "SQLite" if paths == [baseline] else args.runtime.name
        if len(batches) > 1:
            scope = "SQLite and PostgreSQL" if args.with_postgres else f"Combined ({len(batches)} inventories)"
        print(f"{scope} reference outcomes {dict(results)}")
        if len(batches) > 1:
            print(f"{len(extra.keys() & methods.keys())} additional passing definitions beyond {args.runtime.name}")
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
