"""Verify the standalone Blood migration writer against pinned Django fixture classes.

Use the reference Python environment and a new output directory. Neither the
ten comparisons nor the independent binding tests change port inventory credit.
"""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "migrationwriter"
PROBE = ROOT / "depthchecks/custom_writer_probe.blood"
sys.path.insert(0, str(ROOT / "compatibility"))
from expected_failures import extract
from check_migration_depth import coverage


def django_reference(root, folder):
    """Run the actual tests. Observe original top-level serializer return values."""
    sys.path.insert(0, str(root / "tests"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "test_sqlite"
    import django
    from django.conf import settings
    settings.INSTALLED_APPS = ["django.contrib.contenttypes", "migrations"]
    django.setup()
    from django.db.migrations.writer import MigrationWriter, OperationWriter
    from migrations.test_writer import OperationWriterTests, WriterTests

    cases = list(unittest.defaultTestLoader.loadTestsFromTestCase(OperationWriterTests))
    cases.append(WriterTests("test_custom_operation"))
    rows = {}
    original = OperationWriter.serialize
    module = MigrationWriter.as_string
    active = False

    def operation_output(writer):
        nonlocal active
        if active:
            return original(writer)
        active = True
        try:
            text, imports = original(writer)
            observed.append((text, sorted(imports)))
            return text, imports
        finally:
            active = False

    def module_output(writer):
        # The clock-dependent version header is not part of this comparison.
        result = module(writer)
        observed.append((module(MigrationWriter(writer.migration, include_header=False)), []))
        return result

    with (folder / "django.log").open("x", encoding="utf-8") as log:
        for case in cases:
            name = case.id().rsplit(".", 1)[-1]
            observed = []
            watch = (patch.object(MigrationWriter, "as_string", module_output) if name == "test_custom_operation"
                     else patch.object(OperationWriter, "serialize", operation_output))
            with watch:
                result = unittest.TextTestRunner(stream=log, verbosity=2).run(case)
            if (not result.wasSuccessful() or result.testsRun != 1 or result.skipped or
                    result.expectedFailures or len(observed) != 1 or name in rows):
                raise ValueError(f"Unverified reference {case.id()}")
            text, imports = observed[0]
            rows[name] = {"method": case.id(), "source": text, "imports": imports}
    separate = {label for label, script, _, _ in coverage() if script == "scripts/check_custom_writer.py"}
    if len(rows) != 10 or separate != {row["method"] for row in rows.values()}:
        raise ValueError("Unexpected Django writer fixture set")
    (folder / "django.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return rows


def verify_module(source):
    """Called only after exact comparison with trusted, version-pinned output."""
    from custom_migration_operations import operations, more_operations
    from django.db import migrations
    scope = {}
    exec(compile(source, "<verified Blood migration>", "exec"), scope)
    migration = scope["Migration"]
    expected = [operations.TestOperation, operations.CreateModel, migrations.CreateModel, more_operations.TestOperation]
    if (not issubclass(migration, migrations.Migration) or migration.dependencies or
            [type(op) for op in migration.operations] != expected or
            migration.operations[2].name != "MyModel" or expected[0] is expected[3]):
        raise ValueError("Custom class identity or operation order changed")


def compare(reference, data):
    if len(data) != len(reference) or {r["name"] for r in data} != set(reference):
        raise ValueError("Writer consumer did not run exactly the expected cases")
    for item in data:
        expected = reference[item["name"]]
        if item["source"] != expected["source"] or item["imports"] != expected["imports"]:
            raise ValueError("Serializer mismatch for " + expected["method"])
    source = next(r["source"] for r in data if r["name"] == "test_custom_operation")
    verify_module(source)
    return source


def verify_tests(report, mode):
    names = re.findall(r'^test "([^"]+)" ', (PACKAGE / "writer_tests.blood").read_text(encoding="utf-8"), re.M)
    expected = {"migrationwriter." + name for name in names}
    if not expected or len(expected) != len(names):
        raise ValueError("Invalid unit test names")
    required = {"passed": len(names), "picked": len(names), "executed": len(names), "ok": True,
                "skipped": 0, "failed": 0, "cached": 0, "omitted": 0, "refused": 0, "exit_code": 0,
                "requested_engine": "release" if mode == "release" else "native",
                "sanitizer": "none" if mode == "release" else "asan"}
    if any(report[k] != v for k, v in required.items()):
        raise ValueError("Bad native unit test verdict")
    for case in report["choices"]:
        expected.remove(case["name"])
        if (case["refusal"] or case["cached"] or case["observation"]["stop"] != "Complete" or
                case["observation"]["ran"] < 1):
            raise ValueError("Unverified test " + case["name"])
    if expected:
        raise ValueError("Missing tests " + str(sorted(expected)))
    return len(names)


def inputs():
    files = [*PACKAGE.glob("*.blood"), PACKAGE / "package.lock", PROBE, Path(__file__).resolve()]
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def run(archive, folder):
    folder.mkdir(parents=True)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    summary = {"parity_credit": 0, "inputs": inputs(), "modes": {}}
    with tempfile.TemporaryDirectory(prefix="briar-writer-") as work:
        tmp = Path(work)
        source = extract(archive, tmp)
        reference = django_reference(source, folder)
        library = tmp / "library"
        consumer = tmp / "consumer"
        library.mkdir()
        (consumer / "app").mkdir(parents=True)
        for path in [*PACKAGE.glob("*.blood"), PACKAGE / "package.lock"]:
            shutil.copyfile(path, library / path.name)
        # Import as a real separate package. No framework checkout or ambient
        # Django modules are present in either Blood compilation.
        (consumer / "migrationwriter").mkdir()
        for path in PACKAGE.glob("*.blood"):
            if not path.name.endswith("_tests.blood"):
                shutil.copyfile(path, consumer / "migrationwriter" / path.name)
        (consumer / "workspace.blood").write_text('Workspace { members: ["migrationwriter", "app"] }\n')
        (consumer / "app/package.blood").write_text(
            'Package { name: "writerprobe", entry: "writerprobe.main", deps: [Dep { name: "migrationwriter" }] }\n')
        shutil.copyfile(PROBE, consumer / "app/main.blood")
        subprocess.run(["blood", "pkg", "lock", "--offline"], cwd=consumer, env=env, check=True)
        subprocess.run(["blood", "check", "--frozen"], cwd=consumer, env=env, check=True)
        subprocess.run(["blood", "lint", "--frozen"], cwd=library, env=env, check=True)
        for mode in ("release", "asan"):
            verdict = folder / f"{mode}-tests.json"
            with verdict.open("xb") as stream:
                subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                               cwd=library, env=env, check=True, stdout=stream)
            count = verify_tests(json.loads(verdict.read_bytes()), mode)
            binary = tmp / ("consumer-" + mode)
            subprocess.run(["blood", "build", "--frozen", "--" + mode, "writerprobe.main", "-o", str(binary)],
                           cwd=consumer, env=env, check=True)
            result = subprocess.run([binary], cwd=consumer, env=env, check=True, stdout=subprocess.PIPE)
            (folder / f"{mode}-consumer.json").write_bytes(result.stdout)
            module = compare(reference, json.loads(result.stdout))
            (folder / f"{mode}-migration.py").write_text(module, encoding="utf-8")
            summary["modes"][mode] = {
                "unit_tests": count, "matched_django": len(reference),
                "module_sha256": sha256(module.encode()).hexdigest(),
                "consumer_sha256": sha256(result.stdout).hexdigest(),
            }
            print(f"{mode} verified {count} unit tests and {len(reference)} exact Django comparisons")
    if summary["inputs"] != inputs():
        raise ValueError("Writer inputs changed during verification")
    with (folder / "comparisons.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("method", "source_sha256", "release", "asan"))
        for item in reference.values():
            writer.writerow((item["method"], sha256(item["source"].encode()).hexdigest(), "matched", "matched"))
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    options = parser.parse_args()
    run(options.archive.resolve(), options.reports.resolve())
