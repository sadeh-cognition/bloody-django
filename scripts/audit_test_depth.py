"""Find adaptations needing human review for assertions that bypass higher-level APIs."""
import argparse
from collections import Counter
import csv
import hashlib
import io
from pathlib import Path
import re

from repeated_bodies import bodies

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "compatibility/audits"
REPORT = AUDIT / "test-depth-review.csv"
TEXT = re.compile(r'r#"(?:.|\n)*?"#|"(?:[^"\\]|\\.)*"|//[^\n]*')
CALL = re.compile(r'(?<![A-Za-z0-9_])((?:\w+\.)*\w+)\s*(?:<[^>\n]{1,45}>)?\(')
IGNORE = {"if", "match", "assert", "let", "else", "Some", "None", "Ok", "Err", "catch", "try"}
TRIVIAL = {"len", "is_empty", "contains", "starts_with", "ends_with", "is_none", "is_some", "is_err", "is_ok", "trim"}
DATABASE = {"open_database", "bsqlite.Database.close", "db.exec", "db.query", "db_strings",
            "db_integer", "db_scalar", "db_string"}
SINGLE = {"format_operation_writer", "schema_create_table_sql", "rewrite_static_asset_url"}


def screen(body):
    """This lexical screen cannot see calls hidden in a setup function or interpolated string."""
    cleaned = TEXT.sub(" ", body)
    calls = {name for name in CALL.findall(cleaned)
             if name not in IGNORE and name.split(".")[-1] not in TRIVIAL}
    if re.search(r"(?m)^\s*assert\s+true\s*$", cleaned):
        return "literal success branch"
    if len(calls) == 1 and calls <= SINGLE:
        return next(iter(calls))
    if "db.query" in calls and not any(not n.startswith("setup_") for n in calls - DATABASE):
        return "direct SQL with basic helpers"
    return ""


def named_sources():
    with (ROOT / "compatibility/reports/django-tests.csv").open(newline="", encoding="utf-8") as file:
        inventory = {row["source_name"]: row["upstream"] for row in csv.DictReader(file)}
    with (ROOT / "compatibility/reports/combined-outstanding.csv").open(newline="", encoding="utf-8") as file:
        remaining = {row["method"] for row in csv.DictReader(file)}
    expected = inventory.keys() - remaining
    found = {}
    for path in sorted(ROOT.glob("*/*_tests.blood")):
        relative = path.relative_to(ROOT).as_posix()
        for method, line, text in bodies(relative, path.read_text(encoding="utf-8"), expected):
            if method not in expected:
                continue
            # A label may have both a related core check and a named backend adaptation.
            related = path.parent.name == "framework" and "related" in path.name
            if method not in found or found[method][0] and not related:
                found[method] = related, relative, line, text, inventory[method]
    if set(found) != expected:
        raise ValueError(f"Missing test bodies for {sorted(expected - found.keys())[:5]}")
    return found


def check_retired(sources):
    with (AUDIT / "shallow-5083def.csv").open(newline="", encoding="utf-8") as file:
        retired = list(csv.DictReader(file))
    if len(retired) != 41 or len({r["method"] for r in retired}) != 41:
        raise ValueError("Incomplete history of replaced assertions")
    for row in retired:
        name = row["method"]
        _, file, line, text, _ = sources[name]
        if (file, str(line)) != (row["source"], row["line"]):
            raise ValueError(f"Check the new source location for {name}")
        if hashlib.sha256(text.encode()).hexdigest() == row["retired_sha256"] or screen(text):
            raise ValueError(f"Check for a retired assertion in {name}")


def render():
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["method", "source", "line", "pattern", "body_sha256", "upstream"])
    counts = Counter()
    sources = named_sources()
    check_retired(sources)
    for method, (_, path, line, text, upstream) in sorted(sources.items()):
        reason = screen(text)
        if reason:
            counts[reason] += 1
            writer.writerow([method, path, line, reason, hashlib.sha256(text.encode()).hexdigest(), upstream])
    return stream.getvalue(), len(sources), counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    output, total, groups = render()
    if args.write:
        REPORT.write_text(output, encoding="utf-8")
    if REPORT.read_text(encoding="utf-8") != output:
        raise SystemExit("Depth screen changed. Inspect the sources and regenerate the review list.")
    print(f"Screened {total} methods. {sum(groups.values())} review candidates. No pass or failure inferred.")
    for label, amount in groups.most_common():
        print(f"{amount} {label}")
