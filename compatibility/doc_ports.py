"""Replay the admin documentation methods excluded from both database runs."""
import argparse
import csv
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
import tempfile
import tomllib
import urllib.request

import port_status as ports

ROOT = ports.HOME.parent
sys.path.insert(0, str(ROOT / "scripts"))
import replay_skips

DOCUTILS = "0.23.2"
REPORT = ports.FILES / "docutils-ports.json"
# Each accepted file has been compared with the upstream test bodies.
# Other related tests, including any weaker adaptations, remain uncredited.
SUITES = {
    "admin_doc_http_tests.blood": ("admin_docs.test_views.AdminDocViewTests.",),
    "admin_doc_views_tests.blood": ("admin_docs.test_views.AdminDocView",),
    "admin_doc_models_tests.blood": ("admin_docs.test_views.TestModel",),
    "admin_rst_tests.blood": ("admin_docs.test_utils.TestUtils.",),
}


def original_cases():
    with (ports.FILES / "django-runtime.csv").open(newline="", encoding="utf-8") as stream:
        return selected(csv.DictReader(stream))


def selected(rows):
    cases = {}
    for row in rows:
        name = row["defining_method"]
        if not name.startswith("admin_docs.") or row["python"] != "skipped":
            continue
        label = row["runtime_name"]
        if label in cases:
            raise ValueError(f"Duplicated documentation test {label}")
        cases[label] = name
    if not cases:
        raise ValueError("Missing Django admin documentation inventory")
    return cases


def confirm(cases, results, reasons):
    actual = replay_skips.reconcile(cases, results, reasons)
    for label, (outcome, _) in actual.items():
        if outcome != "passed":
            raise ValueError(f"Documentation replay failed or skipped {label}")


def summary(cases):
    inputs = [Path(__file__), ROOT / "scripts/replay_skips.py", ROOT / "scripts/replay_settings.py",
              ports.HOME / "uv.lock", ports.HOME / "runtime_sqlite.py", ports.FILES / "django-runtime.csv"]
    digest = hashlib.sha256()
    for path in inputs:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return dict(reference_sha256=digest.hexdigest(), docutils=DOCUTILS, python_passed=len(cases), cases=cases)


def paired(cases, index, rows):
    """Only take credit after port_report validated the complete core run."""
    methods = set(cases.values())
    named = {}
    for name, (kind, filename, line) in index.items():
        if filename not in SUITES:
            continue
        if kind != "related" or name not in methods or not name.startswith(SUITES[filename]):
            raise ValueError(f"Unexpected documentation label {filename}:{line} {name}")
        row = rows[name]
        if (row["status"] != "partial" or row["release"] != "pass" or row["asan"] != "pass"
                or row["native_file"] != filename or row["line"] != str(line)):
            raise ValueError(f"Missing native result or wrong source for {name}")
        named[name] = (filename, line)
    return named


def audit():
    cases = original_cases()
    if json.loads(REPORT.read_bytes()) != summary(cases):
        raise ValueError("Stale admin documentation evidence. Run compatibility/doc_ports.py")
    with (ports.FILES / "port-status.csv").open(newline="", encoding="utf-8") as stream:
        rows = {r["source_name"]: r for r in csv.DictReader(stream)}
    return paired(cases, ports.port_index(), rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact locked Django sdist")
    parser.add_argument("--results", type=Path, help="Retain raw Django execution outcomes")
    args = parser.parse_args()
    if version("docutils") != DOCUTILS:
        raise ValueError(f"Use docutils=={DOCUTILS}")
    cases = original_cases()
    evidence = summary(cases)
    with tempfile.TemporaryDirectory(prefix="briar-documentation-") as directory:
        work = Path(directory)
        archive = args.archive
        if not archive:
            lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
            sdist = next(p["sdist"] for p in lock["package"] if p["name"] == "django")
            archive = work / "django.tar.gz"
            with urllib.request.urlopen(sdist["url"], timeout=45) as response:
                archive.write_bytes(response.read(sdist["size"] + 1))
        confirm(cases, *replay_skips.run(archive, work, sorted(cases)))
        if args.results:
            args.results.write_bytes((work / "results.csv").read_bytes())
    if summary(original_cases()) != evidence:
        raise ValueError("Reference inputs changed during documentation replay")
    REPORT.write_text(json.dumps(evidence, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"Passed {len(cases)} Django documentation executions from {len(set(cases.values()))} definitions.")


if __name__ == "__main__":
    main()
