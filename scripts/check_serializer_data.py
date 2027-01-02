"""Cross-read fresh Django serializer exports in a temporary Blood project."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib
import urllib.request
import xml.etree.ElementTree as ET

from check_storage import copy_framework
from replay_skips import reconcile

ROOT = Path(__file__).resolve().parents[1]
COMPATIBILITY = ROOT / "compatibility"
FORMATS = ("json", "jsonl", "python", "xml")
LABELS = [f"serializers.test_data.SerializerDataTests.test_{fmt}_serializer" for fmt in FORMATS]
COUNTS = {"plain": 135, "images": 137}

# Capture only the test's actual matrix export. Forward every invocation
# unmodified, including its return value, to preserve the original assertions.
SETTINGS = """
import json
import os
from pathlib import Path
from runtime_sqlite import *
from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder

original = serializers.serialize

def capture(fmt, objects, *args, **kwargs):
    result = original(fmt, objects, *args, **kwargs)
    if isinstance(objects, list) and len(objects) > 100:
        if fmt not in ("json", "jsonl", "python", "xml"):
            raise ValueError(f"Unexpected export {fmt}")
        path = Path(os.environ["CAPTURE"]) / (fmt + ".txt")
        with path.open("x", encoding="utf-8") as f:
            f.write(result if isinstance(result, str) else json.dumps(result, cls=DjangoJSONEncoder))
    return result

serializers.serialize = capture
"""


def extract(archive, root):
    lock = tomllib.loads((COMPATIBILITY / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    sdist = package["sdist"]
    if not archive:
        archive = root / "django.tar.gz"
        with urllib.request.urlopen(sdist["url"], timeout=45) as response:
            archive.write_bytes(response.read(sdist["size"] + 1))
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != sdist["hash"]:
            raise ValueError("Unexpected Django test archive")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as source:
            source.extractall(root, filter="data")
    return root / ("django-" + package["version"])


def capture(root, django, target):
    target.mkdir()
    evidence = target / "runtime.csv"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "CAPTURE": str(target),
           "UV_PROJECT_ENVIRONMENT": str(root / "python"),
           "PYTHONPATH": os.pathsep.join(map(str, (root, django, COMPATIBILITY))),
           "BRIAR_RUNTIME_CSV": str(evidence)}
    flags = ["--with", "Pillow==13.0.0"] if target.name == "images" else []
    subprocess.run(["uv", "run", "--locked", *flags, "python", str(django / "tests/runtests.py"),
                    "--parallel=1", "--settings=wire_settings", *LABELS], env=env, cwd=COMPATIBILITY, check=True)
    with evidence.open(newline="", encoding="utf-8") as f:
        cases = reconcile({n: n for n in LABELS}, csv.DictReader(f), [])
        if any(outcome != "passed" for outcome, _ in cases.values()):
            raise ValueError("Incomplete Django matrix replay")


def render_probe(folder):
    records = json.loads((folder / "json.txt").read_bytes())
    # Only the generated UUID and ContentType identifier vary by database.
    uid = next(r["pk"] for r in records if r["model"] == "serializers.uuiddata")
    ct = next(r["fields"]["content_type"] for r in records if r["model"] == "serializers.tag")
    if type(ct) is not int or ct < 1 or not re.fullmatch(r"[a-f0-9-]{36}", uid):
        raise ValueError("Unexpected generated identifiers")
    template = Path(__file__).with_name("serializer_wire_probe.blood").read_text(encoding="utf-8")
    return (template.removeprefix("namespace briar").replace("SUITE", folder.name).replace("@ID@", str(ct))
            .replace("@UUID@", uid).replace("@IMAGES@", str(folder.name == "images").lower()))


def xml_element(node):
    # Attribute order and indentation between elements have no meaning here.
    text = (node.text or "").strip() if len(node) else node.text
    return node.tag, sorted(node.attrib.items()), text, [xml_element(child) for child in node]


def records(path, fmt):
    data = path.read_text(encoding="utf-8")
    if fmt == "xml":
        root = ET.fromstring(data)
        if root.tag != "django-objects" or root.attrib != {"version": "1.0"}:
            raise ValueError("Unexpected XML wrapper")
        return [xml_element(child) for child in root]
    if fmt == "jsonl":
        return [json.loads(row) for row in data.splitlines()]
    return json.loads(data)


def compare(workspace):
    total = 0
    for name, count in COUNTS.items():
        for fmt in FORMATS:
            expected = records(workspace / name / (fmt + ".txt"), fmt)
            actual = records(workspace / name / ("native_" + fmt + ".txt"), fmt)
            if len(expected) != count or len(actual) != count:
                raise ValueError(f"{name}/{fmt}: incorrect number of records")
            for number, (a, b) in enumerate(zip(expected, actual, strict=True)):
                # Python equality would accept True == 1 and 2.0 == 2.
                if repr(a) != repr(b):
                    raise ValueError(f"{name}/{fmt}: differing record {number}")
            print(f"{name}/{fmt} matched {count} records")
            total += count
    print(f"Matched {total} serialized records and reloaded all eight Django exports")


def run(root, archive):
    django = extract(archive, root)
    (root / "wire_settings.py").write_text(SETTINGS, encoding="utf-8")
    workspace = root / "framework"
    copy_framework(workspace)
    source = "namespace briar\n"
    for name in COUNTS:
        capture(root, django, workspace / name)
        source += render_probe(workspace / name)
    probe = "wire_tests.blood"
    (workspace / probe).write_text(source, encoding="utf-8")
    subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--asan", probe],
                   env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}, cwd=workspace, check=True)
    compare(workspace)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-wire-") as directory:
        run(Path(directory), args.archive)
