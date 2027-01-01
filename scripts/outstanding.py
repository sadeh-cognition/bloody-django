"""List every missing, partial and unreviewed port from the current Blood sources.

The observations are Django runs, not evidence that the Blood cases passed.
This can be used during a port without an up-to-date native build.
"""
import argparse
import csv
import io
from collections import Counter, defaultdict

from port_report import ports, verify_document
from runtime_report import postgres_baseline, read_runtime


def observations(records):
    outcomes = defaultdict(set)
    for row in records:
        if row["defining_method"] and row["python"] != "fixture skipped":
            outcomes[row["defining_method"]].add(row["python"])
    return {name: next(result for result in ("passed", "expected failure", "skipped")
                       if result in outcomes) for name, outcomes in outcomes.items()}


def build(inventory, index, sqlite, postgres, notes):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["area", "method", "status", "django_sqlite", "django_postgres",
                     "blood_file", "line", "upstream"])
    areas = defaultdict(Counter)
    count = Counter()
    seen = set()
    for row in inventory:
        name = row["source_name"]
        if name in seen:
            raise ValueError(f"Duplicate source definition {name}")
        seen.add(name)
        kind, path, line = index.get(name, ("", "", ""))
        status = {"django": "ported", "related": "partial", "pending": "unreviewed",
                  "pending-related": "unreviewed",
                  "": "unreviewed"}[kind]
        if not kind and notes.get(name) in ("known failing native behavior", "unresolved native behavior"):
            status = "known gap"
        areas[row["area"]][status] += 1
        if status == "ported":
            continue
        primary = sqlite.get(name, "unobserved")
        other = postgres.get(name, "unobserved")
        count["all"] += 1
        if primary == "passed" or other == "passed":
            count["reference_pass"] += 1
        writer.writerow([row["area"], name, status, primary, other, path, line, row["upstream"]])
    if index.keys() - seen:
        raise ValueError("A Blood label has no upstream method")
    return areas, stream.getvalue(), count


def current():
    ports.inventory_hashes()
    reference = read_runtime(ports.FILES / "django-runtime.csv")
    pg = postgres_baseline(reference)
    with (ports.FILES / "template-audit.csv").open(encoding="utf-8", newline="") as file:
        notes = {row["source_name"]: row["status"] for row in csv.DictReader(file)}
    with (ports.FILES / "django-tests.csv").open(encoding="utf-8", newline="") as file:
        return build(csv.DictReader(file), ports.port_index(), observations(reference), observations(pg), notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the outstanding CSV and area table")
    parser.add_argument("--require-complete", action="store_true", help="Fail for any unresolved source method")
    args = parser.parse_args()
    areas, csv_text, counts = current()
    dest = ports.FILES / "outstanding.csv"
    if args.write:
        dest.write_text(csv_text, encoding="utf-8", newline="")
    elif not dest.exists() or dest.read_text(encoding="utf-8") != csv_text:
        raise SystemExit("Stale outstanding list. Run python3 scripts/outstanding.py --write")
    verify_document(areas, write=args.write)
    print(f"{counts['all']:,} unresolved methods, including {counts['reference_pass']:,} "
          "that passed on at least one Django backend")
    if args.require_complete and counts["all"]:
        raise SystemExit("Django coverage is incomplete. See compatibility/reports/outstanding.csv")


if __name__ == "__main__":
    main()
