"""Identify identical Blood checks credited to multiple Django method definitions.

This review queue uses exact body text apart from surrounding indentation.
A match needs inspection. Unique text alone cannot establish equivalence.
"""
from collections import defaultdict
import csv
import hashlib
import io
import re

DECLARATION = re.compile(r'^test "(django|postgres) ([\w.]+)"\s*\{', re.MULTILINE)
END = re.compile(r'^\}[ \t]*$', re.MULTILINE)
HEADER = ("body_sha256", "group_size", "method", "source", "line", "upstream")


def bodies(path, source):
    """Use the project's standalone closing brace or single-line test convention."""
    consumed = 0
    for match in DECLARATION.finditer(source):
        start = match.end()
        label = match[2]
        line = source.count("\n", 0, match.start()) + 1
        if match.start() < consumed:
            raise ValueError(f"{path}:{line} overlapping test declarations")
        stop = source.find("\n", start)
        first = source[start:stop if stop >= 0 else len(source)]
        if first.rstrip().endswith("}"):
            end = start + len(first.rstrip()) - 1
        else:
            closing = END.search(source, start)
            if closing is None:
                raise ValueError(f"{path}:{line} missing closing brace")
            end = closing.start()
        consumed = end + 1
        text = "\n".join(row.strip() for row in source[start:end].strip().splitlines())
        if not text:
            raise ValueError(f"{path}:{line} empty test body")
        yield label, line, text


def inventory(sources, upstream, expected):
    groups = defaultdict(list)
    seen = set()
    for path, source in sources:
        for name, line, body in bodies(path, source):
            if name in seen or name not in upstream:
                raise ValueError(f"{path}:{line} unknown or duplicate method {name}")
            seen.add(name)
            groups[body].append((name, path, line, upstream[name]))
    if expected != seen:
        raise ValueError(f"Incorrect test selection for duplicate review ({len(seen ^ expected)} differences)")
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    count = 0
    for body, rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        key = hashlib.sha256(body.encode()).hexdigest()
        count += len(rows)
        for row in sorted(rows):
            writer.writerow((key, len(rows), *row))
    return out.getvalue(), count


def verify(files, postgres, gis, write=False):
    root = files.parent.parent
    sources = ((p.relative_to(root).as_posix(), p.read_text(encoding="utf-8"))
               for directory in ("framework", "postgres", "gis")
               for p in sorted((root / directory).glob("*_tests.blood")))
    with (files / "port-status.csv").open(encoding="utf-8", newline="") as stream:
        index = {row["source_name"]: row for row in csv.DictReader(stream)}
    expected = {key for key, row in index.items() if row["status"] == "ported"} | set(postgres) | set(gis)
    output, count = inventory(sources, {key: row["upstream"] for key, row in index.items()}, expected)
    dest = files / "repeated-bodies.csv"
    if write:
        dest.write_text(output, newline="", encoding="utf-8")
    elif not dest.exists() or dest.read_text(encoding="utf-8") != output:
        raise ValueError("Stale duplicate review. Run python3 scripts/postgres_report.py --write")
    return count
