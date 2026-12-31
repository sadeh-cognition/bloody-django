"""Index test definitions in a verified Django source archive without importing them."""

import ast
import csv
from collections import Counter
from pathlib import Path
import tokenize


def write_inventory(root: Path, version: str, destination: Path):
    tests = root / "tests"
    rows = []
    skipped = []
    for path in sorted(tests.rglob("*.py")):
        filename = path.relative_to(root).as_posix()
        try:
            with tokenize.open(path) as source:
                tree = ast.parse(source.read(), filename)
        except SyntaxError:
            skipped.append(filename)
            continue
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith("test_"):
                continue
            names = [node.name]
            parent = parents.get(node)
            while parent:
                if isinstance(parent, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.insert(0, parent.name)
                parent = parents.get(parent)
            area = path.relative_to(tests).parts[0]
            module = path.relative_to(tests).with_suffix("").as_posix().replace("/", ".").removesuffix(".__init__")
            candidate = ".".join([module, *names])
            url = f"https://github.com/django/django/blob/{version}/{filename}#L{node.lineno}"
            rows.append((area, candidate, filename, node.lineno, url))
    if not rows:
        raise ValueError("No test definitions in source tree")
    destination.parent.mkdir(exist_ok=True, parents=True)
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["area", "source_name", "file", "line", "upstream"])
        writer.writerows(sorted(rows))
    count_by_area = Counter(row[0] for row in rows)
    print(f"Django {version}: {len(rows)} test definitions, {len({row[2] for row in rows})} files, "
          f"{len(count_by_area)} top-level areas")
    print("Largest areas:", count_by_area.most_common(10))
    print("Files with syntax errors:", skipped)
    print("This inventory identifies source definitions only. It reports no passes or failures.")
