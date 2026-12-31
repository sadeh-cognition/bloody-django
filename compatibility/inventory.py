"""Index test definitions and pinned serializer registrations without importing the tests."""

import ast
import csv
from collections import Counter
from pathlib import Path
import tokenize


def serializer_cases(tree):
    """Expand Django 5.2.20's register_tests loops for the stock serializer registry."""
    for stmt in tree.body:
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        call = stmt.value
        if not isinstance(call.func, ast.Name) or call.func.id != "register_tests":
            continue
        if len(call.args) != 3 or call.keywords or not isinstance(call.args[0], ast.Name):
            raise ValueError(f"Unexpected serializer registration at line {stmt.lineno}")
        pattern = ast.literal_eval(call.args[1])
        for fmt in ("json", "jsonl", "python", "xml", "yaml"):
            yield f"{call.args[0].id}.{pattern % fmt}", stmt.lineno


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
        area = path.relative_to(tests).parts[0]
        module = path.relative_to(tests).with_suffix("").as_posix().replace("/", ".").removesuffix(".__init__")

        def append(name, line):
            url = f"https://github.com/django/django/blob/{version}/{filename}#L{line}"
            rows.append((area, f"{module}.{name}", filename, line, url))

        if module in {"serializers.test_data", "serializers.test_natural"}:
            for name, line in serializer_cases(tree):
                append(name, line)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            # Preserve the conservative test_* inventory. Also include unittest's
            # wider "test" prefix on module-level classes, without pulling in
            # local helpers named test() defined inside another test.
            owner = parents.get(node)
            if not node.name.startswith("test_") and not (
                node.name.startswith("test") and isinstance(owner, ast.ClassDef) and parents[owner] is tree
            ):
                continue
            names = [node.name]
            parent = parents.get(node)
            while parent:
                if isinstance(parent, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.insert(0, parent.name)
                parent = parents.get(parent)
            append(".".join(names), node.lineno)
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
