"""Reconcile the frozen e977d0a cohort with the current validated dashboard."""
from collections import Counter
import csv
import hashlib
from pathlib import Path

AUDITS = Path(__file__).resolve().parents[1] / "compatibility/audits"
# Four fields projected from e977d0a:compatibility/reports/combined-outstanding.csv,
# replacing area with the group number from docs/parity-plan.md.
BASELINE = "0ee43989c8ac7020658d00e1fb6770666238445be64327248e6a8a24ae155efd"
CLASSES = ("consumed definition", "unconditional skip", "expected failure", "unresolved comparison")


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def cohort():
    path = AUDITS / "plan-baseline.csv"
    if hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != BASELINE:
        raise ValueError("Historical parity cohort changed")
    baseline = read(path)
    groups = read(AUDITS / "plan-features.csv")
    if [g["order"] for g in groups] != list(map(str, range(1, 13))):
        raise ValueError("Expected the twelve ordered feature areas")
    directories = {}
    totals = Counter(r["order"] for r in baseline)
    for group in groups:
        for directory in group["test_directories"].split(", "):
            if directory in directories:
                raise ValueError("Duplicate directory " + directory)
            directories[directory] = group["order"]
        if totals[group["order"]] != int(group["baseline"]):
            raise ValueError("Group totals changed")
    for row in baseline:
        if directories[row["method"].partition(".")[0]] != row["order"]:
            raise ValueError("Wrong feature assignment " + row["method"])
    if len(directories) != 102 or len({r["method"] for r in baseline}) != 3386:
        raise ValueError("Incomplete feature plan")
    return baseline, groups


def reconcile(named, notes):
    baseline, groups = cohort()
    named = list(named)
    mapped = {row[0]: row for row in named}
    if len(mapped) != len(named) or mapped.keys() & notes.keys():
        raise ValueError("Duplicate or contradictory method evidence")
    cases = []
    summary = {g["order"]: Counter() for g in groups}
    for row in baseline:
        name, order = row["method"], row["order"]
        counts = summary[order]
        if name in mapped:
            _, adapter, path, line, upstream, review = mapped[name]
            status = "named"
            counts[status] += 1
            if review == "Repeated body":
                counts["shared"] += 1
        else:
            if name not in notes or notes[name]["classification"] not in CLASSES:
                raise ValueError("Missing or unknown gap classification for " + name)
            note = notes[name]
            adapter = path = line = ""
            status = note["classification"]
            upstream, review = note["upstream"], note["reviewer"]
            counts[status] += 1
            counts["open"] += 1
        cases.append({**row, "feature": groups[int(order)-1]["feature"], "status": status,
                      "adapter": adapter, "source": path, "line": line, "upstream": upstream,
                      "review": review})
    totals = [{**g, **{key: summary[g["order"]][key] for key in ("named", "open", *CLASSES, "shared")}}
              for g in groups]
    return cases, totals


def export(destination, named, notes):
    cases, totals = reconcile(named, notes)
    for filename, rows in (("plan-methods.csv", cases), ("plan-progress.csv", totals)):
        with (destination / filename).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return panel(totals)


def panel(totals):
    from html import escape
    opened = sum(group["open"] for group in totals)
    named = sum(group["named"] for group in totals)
    rows = []
    for group in totals:
        reasons = []
        for key, label in zip(CLASSES, ("helper", "skip", "expected failure", "comparison"), strict=True):
            count = group[key]
            if count:
                reasons.append(f"{count} {label}" + ("" if count == 1 else "s"))
        rows.append(f'<tr><td>{group["order"]}. {escape(group["feature"])}</td>'
                    f'<td>{group["named"]} / {group["baseline"]}</td>'
                    f'<td>{group["open"]}</td><td>{", ".join(reasons) or "—"}</td></tr>')
    return f"""<details class="plan" id="plan"><summary>Original 3,386 gaps · {named:,} named · {opened:,} open</summary>
    <p>See <a href="definition-verdicts.csv">each unresolved definition</a>,
    <a href="runner-fixtures.csv">runner fixture omissions</a>,
    <a href="nested-runner.csv">nested runner checks</a>,
    <a href="helper-controls.csv">application callbacks</a> and
    <a href="gis-consumer.csv">GIS decorator checks</a>. These checks grant no extra passes.</p>
    <p>Review the <a href="shared-5083def.csv">14 former shared bodies</a>,
    <a href="shallow-5083def.csv">41 other replacements</a> and
    <a href="test-depth-review.csv">additional screening candidates</a>.
    Each candidate needs comparison with its original assertions.</p>
    <p>These counts track the original plan. They exclude later additions to the inventory.
    Review <a href="plan-methods.csv">individual methods</a>,
    <a href="plan-progress.csv">dependencies and checks</a> and
    <a href="https://github.com/sadeh-cognition/bloody-django/blob/REV/docs/application-surface.md">application limits</a>.</p>
    <table><thead><tr><th>Feature</th><th>Named / plan</th><th>Open</th><th>Reasons</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></details>"""


def summary(out, revision, named, remaining, repeated, blocked):
    """Report the actual strict result, separately from any local build success."""
    if len(remaining) + len(repeated) != blocked:
        raise ValueError("Dashboard and strict review disagree")
    counts = Counter(row["classification"] for row in read(out / "remaining-review.csv"))
    if sum(counts.values()) != len(remaining) or counts.keys() - set(CLASSES):
        raise ValueError("Unaccounted exception in the review")
    groups = read(out / "plan-progress.csv")
    lines = [
        f"# Django review for {revision[:12]}", "",
        f"**Strict method check {'failed' if blocked else 'passed'}.** "
        f"{len(named):,} named adaptations out of {len(named) + len(remaining):,} definitions. "
        f"{len(remaining):,} remain open. "
        f"{len(repeated):,} named methods share test bodies and are flagged separately.", "",
        "| Reason for leaving a definition open | Definitions |", "| --- | ---: |",
    ]
    for key in CLASSES:
        lines.append(f"| {key.capitalize()} | {counts[key]:,} |")
    lines.extend(["", "## Original 3,386 gaps", "",
                  "| Feature | Named | Open |", "| --- | ---: | ---: |"])
    for row in groups:
        lines.append(f'| {row["order"]}. {row["feature"]} | {int(row["named"]):,} | {int(row["open"]):,} |')
    lines.extend([
        f'| Total | {sum(int(row["named"]) for row in groups):,} | {sum(int(row["open"]) for row in groups):,} |',
        "", "## Additional review", "",
        "See [definition-verdicts.csv](definition-verdicts.csv) for control evidence on all open definitions. "
        "See [test-depth-review.csv](test-depth-review.csv) for a separate lexical review of named tests. "
        "Neither adds passing methods.", "",
        "## Production decision", "",
        "The local qualification target is Linux with SQLite. External approval is pending.",
        "This run grants no deployment approval. Review independent security findings, the selected runtime, "
        "service objectives, target load and recovery results, monitoring and rollback with the operator.",
        "", "See the searchable review and its method-level CSV files for exact sources.", "",
    ])
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
