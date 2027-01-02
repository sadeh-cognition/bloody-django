"""Run class-decorated Django tests and verify their Blood implementations."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import mariadb_ports
import platform_ports as platform
import replay_skips

ROOT = platform.ROOT
FORM_FILE = "forms_input_formats_tests.blood"
LABELS = ROOT / "zoned/labels"


def labels():
    data = LABELS.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != "1a443c9d57b3cb4f43700681cfc848158c3594dd917fdc4ede0b09afa1c177f3":
        raise ValueError("Decorated Django inventory changed")
    return set(data.decode().splitlines())


def form_entries(index, rows, requested):
    selected = {}
    manifest = []
    for name, (kind, filename, line) in index.items():
        if filename != FORM_FILE:
            continue
        if kind not in ("related", "django"):
            raise ValueError("Missing native input format test")
        manifest.append(f"briar.{kind} {name}")
        if kind == "related":
            row = rows[name]
            if (row["status"] != "partial" or row["release"] != "pass" or row["asan"] != "pass"
                    or row["native_file"] != filename or row["line"] != str(line)):
                raise ValueError(f"No paired native result for {name}")
            selected[name] = (filename, line)
    if set(selected) != requested or len(manifest) != 36:
        raise ValueError("Incomplete native forms suite")
    return selected, manifest


def plan():
    allowed = labels()
    forms = {name for name in allowed if name.startswith("forms_tests.")}
    entries, summary = platform.identify("zoned", allowed - forms, [
        Path(__file__).resolve(), Path(mariadb_ports.__file__).resolve(), LABELS,
        ROOT / "scripts/translation_settings.py", ROOT / "framework" / FORM_FILE,
    ])
    if set(entries) != allowed - forms:
        raise ValueError("Incomplete time zone tests")
    with (platform.ports.FILES / "port-status.csv").open(newline="", encoding="utf-8") as stream:
        index = {row["source_name"]: row for row in csv.DictReader(stream)}
    tests, manifest = form_entries(platform.ports.port_index(), index, forms)
    entries.update(tests)
    expected = sorted([*summary["native_tests"], *manifest])
    summary.update(methods=sorted(allowed), native_tests=expected,
                   python_passed=len(allowed), release_passed=len(expected), asan_passed=len(expected),
                   explicit_factory=True, translation_override=None)
    return entries, summary


def audit():
    return platform.audit("zoned", plan)


def validate_reference(rows, reasons):
    actual = replay_skips.reconcile({n: n for n in labels()}, rows, reasons)
    if any(status != "passed" for status, _ in actual.values()):
        raise ValueError("Missing successful decorated reference test")


def verify_native(reports, manifest):
    # The complete forms file has native django and related declarations.
    # Require exactly those registered labels, plus all timezone tests.
    subset = {name: item for name, item in platform.ports.port_index().items() if item[1] == FORM_FILE}
    for mode in platform.ports.PRIMARY:
        actual = platform.ports.validate_report(reports / (mode + ".json"), subset, mode)
        if sorted(actual) != manifest:
            raise ValueError(f"Different {mode} native forms and time zone suite")


def run(archive, work, reports):
    _, expected = plan()
    source = mariadb_ports.django_source(archive, work)
    reports.mkdir(parents=True, exist_ok=False)
    data = reports / "django.csv"
    details = reports / "skip-reasons.json"
    env = dict(os.environ, BRIAR_REASONS=str(details), BRIAR_RUNTIME_CSV=str(data),
               BRIAR_TRANSLATION_CASES=str(LABELS), BLOOD_NO_VERDICT_CACHE="1",
               PYTHONPATH=os.pathsep.join(map(str, (source, ROOT / "scripts", ROOT / "compatibility"))))
    subprocess.run([sys.executable, "-B", "tests/runtests.py", "--parallel", "1",
                    "--settings", "translation_settings", "forms_tests", "timezones"],
                   cwd=source, env=env, check=True)
    with data.open(encoding="utf-8", newline="") as stream:
        validate_reference(list(csv.DictReader(stream)), json.loads(details.read_bytes()))
    native = platform.prepare("zoned", work)
    shutil.copyfile(ROOT / "framework" / FORM_FILE, native / FORM_FILE)
    platform.check(native, env)
    for mode in platform.ports.PRIMARY:
        with (reports / (mode + ".json")).open("wb") as stream:
            subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                           cwd=native, env=env, stdout=stream, check=True)
    verify_native(reports, expected["native_tests"])
    if plan()[1] != expected:
        raise ValueError("Decorated suite changed during verification")
    platform.opt.report("zoned").write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("Zoned:", len(expected["methods"]), "definitions,", len(expected["native_tests"]), "native cases in each build")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-zoned-") as tmp:
        work = Path(tmp)
        run(args.archive, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
