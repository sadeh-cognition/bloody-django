"""Run four isolated SQLite fixture and serializer negative controls. Linux, Python 3.11+."""
import argparse
import csv
from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


# Pin every new fixture test, its shared helpers, and each modified source.
# The receipt additionally records all production inputs used by the compiler.
EXPECTED = {
    "fixture_archive.blood": "ba509190c75b8d5a75fac1354607f21e6630fd898157849b08192b24103703c4",
    "fixture_cycles_tests.blood": "b2f2410ffa029b86cb4b4256d37150855e3ecb5e2a66cd4263f3245c0ccd5858",
    "fixture_directory_tests.blood": "2f667ca8f82928567f63837466f69d9faafc181e7474c2c77e57918d3832761d",
    "fixture_django_boundary_tests.blood": "20a4e200e39108dd2a84241f29aa5c6ad5384d5fe962bd8962e087b5512fcd20",
    "fixture_django_inheritance.blood": "eec95876b8737f80eb3090dc2b7f666058dc7ecac9e12db70cbc57ce8b33a888",
    "fixture_django_inheritance_tests.blood": "fe5e5896f0570464c6c3ac3cdb11a00adf3c1c205df83ce4e853fe460eb9a338",
    "fixture_django_input.blood": "37ab491c01ce2a732b103846774b0a0a60f24bb2bec72028ebd3a8f3fe8776f8",
    "fixture_django_loader_tests.blood": "448a1441aea71107447296946d4d02816d6f0f2cb45e0bf3be64ddd4fd71804b",
    "fixture_django_natural_tests.blood": "84fd48f67cbfee80e343a5d4a61d6aad1e3533e1e75e7668fa337040a3f2acc5",
    "fixture_django_objects.blood": "87cd8286732694f43bd03b1ed8a51f135853a0e7ce2aa73620d28c963b2b292d",
    "fixture_django_objects_tests.blood": "06eefbfb99c6a558b6823cf7c1320eaa1fc93e948374a60bd607c947cbe26b4d",
    "fixture_django_output.blood": "53e278bdeddb9f57f7112aaf2706aa3c0c20811c219c8536c791b5c251fd009d",
    "fixture_django_output_tests.blood": "67aa41d2f74c593d75383c8808dd32afffd600f2a047c7aaf265cb1a6ee21be6",
    "fixture_django_query.blood": "d685f045e5e119b4bf68efaf1ac4ca60850fa6a3460ce8db07e147d773aaa35f",
    "fixture_django_serial_tests.blood": "356d6ca5c3fda24c0b19dbcf36fcd210e9b10ee4b64bf0aae0d2f4106df23fcb",
    "fixture_django_sources_tests.blood": "d9050f92a1277ce358d0d6491c23537a0bf3803369373feff59c997f70c89425",
    "fixture_django_xml.blood": "c5d3e226d6dc0d89591e7b0b1fe52828b206407e191cef87890295b299463dcd",
    "fixture_export.blood": "da3b08bfb1df697b49e5020a61e3273ec4fad6b3dce894d43560ccccd074078b",
    "fixture_export_tests.blood": "1eac4069149caa6f92a6c31e0b7d5079a7d09ca075faa32f3b65c51547229643",
    "fixture_loader.blood": "aa319127fab2af165c53f0a97e13b001888339873734294b6a76e3ad16875660",
    "fixture_loader_tests.blood": "d7005fc16f24158c19527bbb32de8debfe01aa4df1072eeaf10ad1dcaed9e129",
    "fixture_order.blood": "adcdfe41c8eb4eb06abe8bfb3295b4efd3be69ccc915af2e3f10e0aed7c43a78",
    "fixture_order_tests.blood": "b6965bed9b43b37c5037f5216e3f77049794e8b67be1a96bbd8b196499af3786",
}

LOADER = "fixture_django_loader_tests.blood"
SERIAL = "fixture_django_serial_tests.blood"
QUERY = "fixture_django_query.blood"
REGRESS = "django fixtures_regress.tests.TestFixtures."
SERIALIZER = "django serializers.tests.SerializersTestBase."
TEST_COUNT = 43
CASES = (
    ("baseline", None, "", "", ()),
    # Skip pre-save dispatch for objects with an explicit primary key.
    ("pre-save", "fixture_loader.blood",
     "    for row in install.records { before_save(row)? }\n",
     "    for row in install.records { if row.pk is .Null { before_save(row)? } }\n",
     ((REGRESS + "test_field_value_coerce", LOADER, 160),)),
    # Confuse a null text field with an empty string but preserve a null FK.
    ("xml-null", "fixture_django_xml.blood",
     "            first.children.is_empty() && first.text.trim().is_empty() { return .Null }\n",
     '            first.children.is_empty() && first.text.trim().is_empty() { if field.kind is .Text { return .Text("") }; return .Null }\n',
     ((REGRESS + "test_pretty_print_xml", LOADER, 180),)),
    # Project only the primary key when natural key columns are needed.
    ("natural-projection", QUERY,
     "    let as_keys = natural && !target.natural_key.is_empty()\n",
     "    let as_keys = false\n",
     ((SERIALIZER + "test_serialize_no_only_pk_with_natural_keys", SERIAL, 76),)),
    # Index a nested prefetch under its terminal field instead of the owner.
    ("nested-prefetch", QUERY,
     "        loaded.push(parts[0].clone())\n",
     "        loaded.push(parts[parts.len()-1].clone())\n",
     ((SERIALIZER + "test_serialize_prefetch_related_m2m", SERIAL, 92),
      (SERIALIZER + "test_serialize_prefetch_related_m2m_with_natural_keys", SERIAL, 109))),
    ("restored", None, "", "", ()),
)
TOTALS = re.compile(r"executed=(\d+) passed=(\d+) failed=(\d+) skipped=(\d+) refused=(\d+)")
ASSERTION = re.compile(
    r"^briar\.(?P<label>[^\n]+) \(depth [^\n]+\) native\n"
    r"  fail cases=1: blood failure: assert failed in briar:briar\.(?P=label) "
    r"\((?P<file>[^:\n()]+\.blood):(?P<line>\d+)\)$", re.M
)


def digest(path):
    if not path.is_file() or path.is_symlink():
        raise RuntimeError(f"Expected a regular file: {path}")
    return sha256(path.read_bytes()).hexdigest()


def verify(root, expected):
    for name, value in expected.items():
        if digest(root / name) != value:
            raise RuntimeError(f"Unexpected source for {name}")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stage(source, project):
    """Use regular copies of the package, production files and fixture tests only."""
    project.mkdir()
    (project / "native").mkdir()
    paths = [source / "package.lock", source / "blood-lint.json"]
    paths.extend(source.glob("native/*.so"))
    paths.extend(path for path in source.glob("*.blood")
                 if not path.name.endswith("_tests.blood") or path.name in EXPECTED)
    origins = {str(path.relative_to(source)): digest(path) for path in paths}
    for name in origins:
        shutil.copyfile(source / name, project / name)
    verify(project, EXPECTED)
    verify(project, origins)
    return origins


def check_run(phase, result, failures, totals, actual):
    want = len(failures)
    if (result.returncode != int(bool(want)) or sorted(actual) != sorted(failures)
            or totals != (TEST_COUNT, TEST_COUNT - want, want, 0, 0)):
        raise RuntimeError(f"Unexpected test results for {phase}. See {phase}.log")


def execute(project, evidence, originals):
    tests = sorted(name for name in EXPECTED
                   if name.startswith("fixture_django_") and name.endswith("_tests.blood"))
    command = ["blood", "test", "--frozen", "--engine", "native", *tests]
    settings = dict(BLOOD_JOBS="2", BLOOD_NO_VERDICT_CACHE="1", BLOOD_TEST_COHORT="1")
    env = dict(os.environ, **settings)
    prefix = " ".join(f"{key}={value}" for key, value in settings.items())
    (evidence / "commands.txt").write_text(
        prefix + " " + " ".join(command) + "\n"
        + subprocess.check_output(["blood", "--version"], text=True), encoding="utf-8")
    (evidence / "inputs.sha256").write_text(
        "".join(f"{value}  {name}\n" for name, value in sorted(originals.items())), encoding="utf-8")
    with ((evidence / "status.csv").open("w", newline="", encoding="utf-8") as report,
          (evidence / "failures.csv").open("w", newline="", encoding="utf-8") as detail):
        summary = csv.writer(report, lineterminator="\n")
        failed = csv.writer(detail, lineterminator="\n")
        summary.writerow(["phase", "utc_start", "utc_end", "source", "sha256", "exit",
                          "executed", "passed", "failed", "skipped", "refused"])
        failed.writerow(["phase", "label", "file", "line", "assertion"])
        for phase, name, before, after, failures in CASES:
            verify(project, originals)
            if name:
                path = project / name
                original = path.read_text(encoding="utf-8")
                if name.endswith("_tests.blood") or original.count(before) != 1:
                    raise RuntimeError("The mutation requires one unique production line.")
                changed = original.replace(before, after)
                patch = unified_diff(original.splitlines(True), changed.splitlines(True),
                                     "a/framework/" + name, "b/framework/" + name)
                (evidence / f"{phase}.patch").write_text("".join(patch), encoding="utf-8")
            try:
                if name:
                    path.write_text(changed, encoding="utf-8")
                value = digest(path) if name else ""
                start = now()
                result = subprocess.run(command, cwd=project, env=env, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, timeout=600)
                stop = now()
                (evidence / f"{phase}.log").write_text(result.stdout, encoding="utf-8")
                rows = TOTALS.findall(result.stdout)
                if len(rows) != 1:
                    raise RuntimeError(f"Missing or ambiguous totals for {phase}. See {phase}.log")
                totals = tuple(map(int, rows[0]))
                actual = [(label, file, int(line)) for label, file, line in ASSERTION.findall(result.stdout)]
                summary.writerow([phase, start, stop, name or "", value, result.returncode, *totals])
                report.flush()
                print(phase, result.returncode, totals, actual, flush=True)
                check_run(phase, result, failures, totals, actual)
                for label, file, line in actual:
                    statement = (project / file).read_text(encoding="utf-8").splitlines()[line - 1].strip()
                    if not statement.startswith("assert "):
                        raise RuntimeError(f"Expected direct assertion at {file}:{line}")
                    failed.writerow([phase, label, file, line, statement])
                detail.flush()
            finally:
                if name:
                    path.write_text(original, encoding="utf-8")
                verify(project, originals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("evidence", type=Path, help="A new directory outside the package")
    args = parser.parse_args()
    source = args.framework.resolve(strict=True)
    target = args.evidence.resolve()
    if target.is_relative_to(source):
        parser.error("Choose a separate evidence folder.")
    verify(source, EXPECTED)
    target.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="briar-fixture-control-") as work:
        project = Path(work) / "framework"
        manifest = stage(source, project)
        try:
            execute(project, target, manifest)
        finally:
            verify(source, manifest)
