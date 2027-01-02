"""Identify identical Blood checks credited to multiple Django method definitions.

This review queue uses exact body text apart from surrounding indentation.
A match needs inspection. Unique text alone cannot establish equivalence.
"""
from collections import defaultdict
import csv
import hashlib
import io
import re

DECLARATION = re.compile(r'^test "(django|postgres|related|images|jinja|yaml|watchman|oldsqlite|maria105|mysql80|geomysql|postgis|thirdparty|oracle|georuntime|tracing|gdal39|winpaths|zoned|memcached|redis|mariadb|changelist|arrays|docviews|hashers|annotations) ([\w.]+)"\s*\{', re.MULTILINE)
END = re.compile(r'^\}[ \t]*$', re.MULTILINE)
HEADER = ("body_sha256", "group_size", "method", "source", "line", "upstream")


# Deliberately narrow. Look for checks consisting only of literals, local
# aliases, operators and elementary string/collection methods. Calls into
# the framework (including test helpers) require separate semantic review.
LITERALS = re.compile(
    r'"(?:[^"\\]|\\.)*"|//[^\n]*|\b(?:true|false|assert|contains|starts_with|ends_with|'
    r'len|is_empty|None|Some|Ok|Err|to_string|to_int|is_some|is_none|is_err|is_ok|trim|'
    r'to_uppercase|to_lowercase|not|and|or|as|u64|i64|f64|i32|usize)\b'
)


def literal_only(body):
    if re.search(r'\$\{[^}]*\(', body):
        return False
    source = LITERALS.sub(" ", body)
    bindings = set(re.findall(r"\blet\s+(\w+)\s*(?::\s*)?=", source))
    names = set(re.findall(r"\b[a-zA-Z_]\w*\b", source))
    return not names - bindings - {"let"}


def bodies(path, source, additional=()):
    """Use the project's standalone closing brace or single-line test convention."""
    consumed = 0
    for match in DECLARATION.finditer(source):
        start = match.end()
        label = match[2]
        if match[1] == "related" and label not in additional:
            continue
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


def fixture_only(body):
    """Flag old struct/collection echoes. An API call still needs semantic review."""
    if re.search(r'\$\{[^}]*\(', body):
        return False
    return not re.search(r'\b[a-z_]\w*\s*(?:<[^>]+>)?\s*\(', LITERALS.sub(" ", body))


def inventory(sources, upstream, expected, reviewed=(), retired=None, additional=()):
    groups = defaultdict(list)
    seen = set()
    for path, source in sources:
        for name, line, body in bodies(path, source, additional):
            if name in seen or name not in upstream:
                raise ValueError(f"{path}:{line} unknown or duplicate method {name}")
            previous = (retired or {}).get(name, ())
            if isinstance(previous, str):
                previous = (previous,)
            if previous and hashlib.sha256(body.encode()).hexdigest() in previous:
                raise ValueError(f"{path}:{line} retired assertion restored for {name}")
            if literal_only(body):
                raise ValueError(f"{path}:{line} literal-only check for {name}")
            if name in reviewed and fixture_only(body):
                raise ValueError(f"{path}:{line} fixture-only check for {name}")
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


def shared_baseline(files):
    """The seven pairs reviewed at 5083def must stay retired even if only one member regresses."""
    path = files.parent / "audits" / "shared-5083def.csv"
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != "1438ff3ff08141d09f4e4bdf584eb289912e815f06bdc73464ef41456c2e4e65":
        raise ValueError("The original review of seven shared pairs changed")
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def verify(files, postgres, gis, write=False, translations=None, docs=None, smtp=None, cli=None, extensions=None):
    extensions = extensions or {}
    root = files.parent.parent
    sources = ((p.relative_to(root).as_posix(), p.read_text(encoding="utf-8"))
               for directory in ("framework", "postgres", "gis", "gettext", "smtp", *extensions)
               for p in sorted((root / directory).glob("*_tests.blood")))
    with (files / "port-status.csv").open(encoding="utf-8", newline="") as stream:
        index = {row["source_name"]: row for row in csv.DictReader(stream)}
    expected = {key for key, row in index.items() if row["status"] == "ported"} | set(postgres) | set(gis) | set(translations or {}) | set(docs or {}) | set(smtp or {}) | set(cli or {})
    expected.update(set().union(*extensions.values()))
    reviewed = set()
    findings = files.parent / "audits" / "fixtures-09cfa47.csv"
    if findings.is_file():
        with findings.open(encoding="utf-8", newline="") as stream:
            reviewed = {row["method"] for row in csv.DictReader(stream)}
    retired = {}
    audit = files.parent / "audits" / "rechecks-ecff000.csv"
    # replacement_report verifies the complete historical input, including
    # these SHA-256 values, before the combined report invokes this check.
    if audit.is_file():
        with audit.open(encoding="utf-8", newline="") as stream:
            retired = {row["method"]: row["retired_body_sha256"] for row in csv.DictReader(stream)
                       if row["retired_body_sha256"]}
    for row in shared_baseline(files):
        name = row["method"]
        retired[name] = (retired.get(name), row["body_sha256"])
    output, count = inventory(sources, {key: row["upstream"] for key, row in index.items()},
                              expected, reviewed, retired, set(docs or {}) | set(cli or {}) | set(extensions.get("zoned", {})))
    dest = files / "repeated-bodies.csv"
    if write:
        dest.write_text(output, newline="", encoding="utf-8")
    elif not dest.exists() or dest.read_text(encoding="utf-8") != output:
        raise ValueError("Stale duplicate review. Run python3 scripts/postgres_report.py --write")
    return count
