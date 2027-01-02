"""Compare Django source syntax for the existing repeated Blood body audit.

This command grants no credit. Identical functions may use different fixtures,
inheritance, settings or runtime data. Registration-based cases need manual review.
"""
import argparse
import ast
from collections import Counter, defaultdict
import csv
import hashlib
import io
from pathlib import Path
import tarfile
import tokenize
import tomllib

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "compatibility/reports"


def signatures(data):
    """Keep arguments, decorators, sync/async and statements. Ignore only name and docstring."""
    charset, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
    tree = ast.parse(data.decode(charset))
    result = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        name = node.name
        node.name = "_test_"
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
        result[node.lineno] = (name, ast.dump(node, include_attributes=False))
        node.name = name
    return result


def compare(rows, inventory, sources):
    """Categorize groups without treating the syntax match as approval."""
    groups = defaultdict(list)
    for row in rows:
        meta = inventory[row["method"]]
        group = row["body_sha256"]
        if meta["upstream"] != row["upstream"]:
            raise ValueError(f'Mismatched Django URL for {row["method"]}')
        symbol = sources[meta["file"]].get(int(meta["line"]))
        if symbol is None and meta["file"] not in (
                "tests/serializers/test_data.py", "tests/serializers/test_natural.py"):
            raise ValueError(f'No function at {meta["upstream"]}')
        if symbol and symbol[0] != row["method"].split(".")[-1]:
            raise ValueError(f'Unexpected function at {meta["upstream"]}')
        groups[group].append((row, symbol[1] if symbol else None))
    for group, items in groups.items():
        values = {sig for _, sig in items}
        state = ("registration" if None in values else
                 "different" if len(values) > 1 else "matching")
        for row, _ in items:
            if len(items) != int(row["group_size"]) or len(items) < 2:
                raise ValueError(f"Incomplete group {group}")
            yield {"django_syntax": state, **row}


def load_sources(archive, paths, inspect=signatures):
    lock = tomllib.loads((ROOT / "compatibility/uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != package["sdist"]["hash"]:
            raise ValueError("The Django archive does not match uv.lock")
        stream.seek(0)
        prefix = f'django-{package["version"]}/'
        sources = {}
        with tarfile.open(fileobj=stream, mode="r|gz") as tar:
            for member in tar:
                if not member.isfile() or not member.name.startswith(prefix):
                    continue
                path = member.name[len(prefix):]
                if path in paths:
                    sources[path] = inspect(tar.extractfile(member).read())
    if sources.keys() != paths:
        raise ValueError("Missing Django source files")
    return sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with (REPORTS / "django-tests.csv").open(newline="", encoding="utf-8") as file:
        inventory = {row["source_name"]: row for row in csv.DictReader(file)}
    with (REPORTS / "repeated-bodies.csv").open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
        header = ["django_syntax", *reader.fieldnames]
    names = {inventory[r["method"]]["file"] for r in rows}
    results = list(compare(rows, inventory, load_sources(args.archive, names)))
    with args.output.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    for key, n in sorted(Counter(r["django_syntax"] for r in results).items()):
        count = len({r["body_sha256"] for r in results if r["django_syntax"] == key})
        print(f"{key} Django syntax in {count} groups of {n} methods")


if __name__ == "__main__":
    main()
