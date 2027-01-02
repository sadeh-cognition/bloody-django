#!/usr/bin/env python3
"""Compare test_storage fixture bytes and literal assertions to Django 5.2.20.

This only verifies inputs and assertions. Running Blood is a separate step.
Pass the paths to Django's tests/ and Briar's framework/ as positional arguments.
"""
import ast
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

if not __debug__:
    raise SystemExit("Run fixture verification without Python optimization")

django = Path(sys.argv[1]) / "staticfiles_tests"
framework = Path(sys.argv[2])
python_source = django / "test_storage.py"
assert hashlib.sha256(python_source.read_bytes()).hexdigest() == "3500e6227fa207bf5754f949280f2368e1f8b5fac649917901e427b8e579afab"
source = (framework / "static_postprocess_tests.blood").read_text()
docs = django / "project/documents"
files = {
    str(f.relative_to(docs).as_posix()): f
    for f in (docs / "cached").rglob("*")
    if f.is_file()
}
for name in "absolute_root.css absolute_root.js styles_root.css nested/js/nested.js test/file.txt".split():
    files[name] = docs / name
for name in ("test/nonascii.css", "test/window.png"):
    files[name] = django / "apps/test/static" / name
for name in ("loop/bar.css", "loop/foo.css", "loop/baz.css", "faulty/faulty.css", "nonutf8/nonutf8.css", "static_url_slash/ignored.css"):
    files[Path(name).name] = django / "project" / name
extracted = {}
for key, verb, quoted in re.findall(
    r'^        "([^"]+)" => std\.(bytes\.of_str|enc\.base64_decode_vec)\(("(?:[^"\\]|\\.)*")', source, re.M
):
    assert key not in extracted
    literal = json.loads(quoted)
    extracted[key] = literal.encode() if verb.startswith("bytes") else base64.b64decode(literal, validate=True)
assert len(files) == len(extracted) == 40
for key, file in files.items():
    assert extracted[key] == file.read_bytes(), key
    assert source.count(f'"{key}"') > 1, f"unused fixture {key}"

methods = {
    f"{cls.name}.{method.name}": method
    for cls in ast.parse(python_source.read_text()).body
    if isinstance(cls, ast.ClassDef)
    for method in cls.body
    if isinstance(method, ast.FunctionDef) and method.name.startswith("test_")
}
cases = {}
for case in source.split('test "django staticfiles_tests.test_storage.')[1:]:
    name, body = case.split('" {',1)
    assert name in methods and name not in cases, name
    assert "rewrite_static_asset_url" not in body
    cases[name] = body
assert len(cases) == 37
n = 0
for name, body in cases.items():
    for node in ast.walk(methods[name]):
        if not isinstance(node, ast.Constant):
            continue
        if isinstance(node.value, bytes):
            value = node.value.decode()
        elif isinstance(node.value, str) and (
            re.search(r"\.([0-9a-f]{12}|deploy12345)\.",node.value)
            or node.value.startswith("Post-processing '")
        ):
            value = node.value
        else:
            continue
        escaped = json.dumps(value,ensure_ascii=False)[1:-1]
        assert escaped in body or value in body, (name,value)
        n += 1
print(f"Verified {len(files)} fixtures, {len(cases)} methods, {n} literal expectations.")
