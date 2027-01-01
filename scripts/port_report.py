"""Audit recorded Django ports without compiling or reusing verdicts to certify a build."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))

import port_status as ports


def audit():
    def read(name):
        return json.loads((ports.FILES / name).read_text(encoding="utf-8"))

    results = read("native.json")
    original = read("django-ports.json")
    source = ports.evidence_hash()
    if not (source == results["source_sha256"] == original["source_sha256"]
            and results["django"] == original["django"] == "5.2.20"
            and ports.inventory_hashes() == original["inventory_sha256"]):
        raise ValueError("Source, inventory or evidence changed. Run scripts/verify.sh")
    names = ports.port_index()
    labels = sorted(n for n, (kind, _, _) in names.items() if kind in ports.REFERENCE_KINDS)
    inherited = {n: ports.runnable(n) for n in labels if ports.runnable(n) != n}
    if not labels or original["labels"] != labels or original["inherited"] != inherited:
        raise ValueError("Django labels or inherited methods differ from source")
    if results["release_passed"] != results["asan_passed"] or results["release_passed"] < len(ports.native_labels(names)):
        raise ValueError("Native verdict counts disagree")

    extras = {key for key in results if key.endswith("_passed")} - {"release_passed", "asan_passed"}
    if extras and (extras != {"ubsan_passed", "tsan_passed"} or
                   any(results[key] != results["release_passed"] for key in extras)):
        raise ValueError("Additional native verdict counts disagree")

    def rows(name):
        with (ports.FILES / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    evidence = rows("port-status.csv")
    definitions = rows("django-tests.csv")
    templates = {r["source_name"]: r["status"] for r in rows("template-audit.csv")}
    if not len(evidence) == len(definitions) == results["definitions"]:
        raise ValueError("Missing or unexpected inventory records")
    if set(names) - {r["source_name"] for r in definitions}:
        raise ValueError("Unknown Blood port label")
    areas = defaultdict(Counter)
    statuses = Counter()
    for item, verdict in zip(definitions, evidence, strict=True):
        name = item["source_name"]
        kind, path, line = names.get(name, ("", "", ""))
        note = templates.get(name, "")
        if kind in ports.PENDING_KINDS:
            note = ports.PENDING_NOTE
        state = {"django": "ported", "related": "partial"}.get(kind, "unreviewed")
        if not kind and note in ("known failing native behavior", "unresolved native behavior"):
            state = "known gap"
        blood = "pass" if kind in ports.NATIVE_KINDS else ""
        python = "pass" if kind in ports.REFERENCE_KINDS else ""
        expected = dict(source_name=name, status=state, native_file=path, line=str(line),
                        release=blood, asan=blood, python=python, note=note, upstream=item["upstream"])
        if verdict != expected:
            raise ValueError(f"Unmatched test evidence for {name}")
        statuses[state] += 1
        areas[item["area"]][state] += 1
    if dict(statuses) != results["statuses"]:
        raise ValueError("Summary counts do not match test records")
    return areas


def table(areas):
    for area, counts in sorted(areas.items()):
        total = sum(counts.values())
        yield (area, total, counts["ported"], counts["partial"], counts["known gap"],
               counts["unreviewed"], total - counts["ported"])


def coverage_markdown(areas):
    """Derive area rows and labels from the same verified data as the CSV."""
    rows = [r for r in table(areas) if r[2] or r[3] or r[4]]
    totals = sum(areas.values(), Counter())
    remaining = sum(totals.values()) - totals["ported"]
    lines = [
        "### Areas with native adaptations",
        "",
        f"**{remaining:,} unresolved in the core suite** across {len(areas):,} areas. The core inventory includes "
        f"{totals['ported']:,} named ports, {totals['partial']:,} partial and "
        f"{totals['unreviewed']:,} unreviewed methods. See the [combined list](../compatibility/reports/combined-outstanding.csv) after adapter checks. "
        "The [full CSV](../compatibility/reports/port-areas.csv) includes areas with no adaptations.",
        "",
        "| Django area | Named ports | Partial | Remaining | Source definitions |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for area, total, ported, partial, _, _, remaining in rows:
        lines.append(f"| `{area}` | {ported:,} | {partial:,} | {remaining:,} | {total:,} |")
    return "\n".join(lines)


def coverage_document(text, areas):
    start = "### Areas with native adaptations\n"
    end = "\n\nOf the "
    if text.count(start) != 1:
        raise ValueError("Missing or repeated coverage table heading")
    before, _, previous = text.partition(start)
    _, marker, after = previous.partition(end)
    if not marker:
        raise ValueError("Missing text below coverage table")
    return before + coverage_markdown(areas) + marker + after


def verify_document(areas, *, write=False, path=ROOT / "docs/porting.md"):
    text = path.read_text(encoding="utf-8")
    expected = coverage_document(text, areas)
    if text == expected:
        return
    if not write:
        raise ValueError("Stale coverage table. Run python3 scripts/port_report.py --write-doc")
    path.write_text(expected, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Write one row per Django test area")
    parser.add_argument("--area", help="Limit terminal output to a single area")
    parser.add_argument("--require-complete", action="store_true", help="Fail for any unresolved method in scope")
    docs = parser.add_mutually_exclusive_group()
    docs.add_argument("--check-doc", action="store_true", help="Reject stale or duplicated coverage table rows")
    docs.add_argument("--write-doc", action="store_true", help="Rebuild the Markdown coverage table")
    args = parser.parse_args()
    areas = audit()
    if args.check_doc or args.write_doc:
        verify_document(areas, write=args.write_doc)
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as file:
            output = csv.writer(file, lineterminator="\n")
            output.writerow(["area", "definitions", "ported", "partial", "known_gap", "unreviewed", "remaining"])
            output.writerows(table(areas))
    if args.area:
        if args.area not in areas:
            parser.error("Unknown Django source area")
        areas = {args.area: areas[args.area]}
    counts = sum(areas.values(), Counter())
    total = sum(counts.values())
    print(f"{len(areas)} areas, {total} source definitions, {counts['ported']} named ports, "
          f"{total - counts['ported']} unresolved in the core suite ({counts['partial']} partial, {counts['unreviewed']} unreviewed)")
    if args.require_complete and counts["ported"] != total:
        raise SystemExit(f"Incomplete Django coverage. {total-counts['ported']} definitions remain unresolved.")


if __name__ == "__main__":
    main()
