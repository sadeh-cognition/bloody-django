"""Reconcile the frozen SQL review with the live tests and optional fresh Blood runs.

The ledger tracks source changes, not additional successful Django comparisons.
"""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from audit_test_depth import named_sources, screen, TEXT
from replay_sql_reference import ROOT, AUDIT, baseline

LEDGER = AUDIT / "sql-replacements.csv"


def reconcile(before, sources):
    result = {}
    initial = {r["body_sha256"] for r in before.values()}
    replacements = set()
    for method, row in sorted(before.items()):
        _, file, line, text, upstream = sources[method]
        sha = hashlib.sha256(text.encode()).hexdigest()
        if upstream != row["upstream"]:
            raise ValueError(f"Changed Django source for {method}")
        if sha == row["body_sha256"]:
            if screen(text) != row["pattern"] or file != row["source"]:
                raise ValueError(f"Unchanged SQL check was reclassified for {method}")
            continue
        if not (file.startswith("framework/sql_") and file.endswith("_tests.blood")):
            raise ValueError(f"Review changes outside the replacement suites for {method}")
        if sha in initial or sha in replacements or screen(text):
            raise ValueError(f"Repeated or screened replacement for {method}")
        if "assert " not in TEXT.sub("", text):
            raise ValueError(f"No assertion in {method}")
        replacements.add(sha)
        result[method] = (file, line, sha, upstream)
    return result


def ledger(rows):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["method", "source", "line", "body_sha256", "upstream"])
    for name, row in sorted(rows.items()):
        writer.writerow([name, *row])
    return stream.getvalue()


def verify(report, expected, mode):
    if not (report["scope"].lower() == "workspace" and report["ok"] is True
            and report["picked"] == report["executed"] == report["passed"] == len(expected)
            and all(report[key] == 0 for key in ("cached", "failed", "refused", "skipped", "omitted", "exit_code"))
            and report["release"] is (mode == "release")
            and report["requested_engine"] == ("release" if mode == "release" else "native")
            and report["sanitizer"] == ("none" if mode == "release" else mode)):
        raise ValueError(f"Invalid {mode} totals or settings")
    observed = {}
    for case in report["choices"]:
        name = case["name"]
        obs = case["observation"]
        if (name in observed or case["cached"] or obs["stop"] != "Complete" or
                obs["ran"] < 1 or obs["budget_reached"]):
            raise ValueError(f"Invalid observation for {name}")
        observed[name] = case["path"]
    if observed != expected:
        raise ValueError("Selected test names or paths differ from the replacement ledger")


def execute(rows, mode, reports):
    framework = ROOT / "framework"
    expected = {"briar.django " + k: Path(v[0]).name for k, v in rows.items()}
    with tempfile.TemporaryDirectory(prefix="briar-sql-") as directory:
        work = Path(directory)
        shutil.copytree(framework / "native", work / "native")
        for path in [*framework.glob("*.blood"), framework / "package.lock"]:
            if not path.name.endswith("_tests.blood") or path.name in expected.values():
                shutil.copyfile(path, work / path.name)
        digest = hashlib.sha256()
        for path in sorted(work.rglob("*")):
            if path.is_file():
                digest.update(path.relative_to(work).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
        (reports / f"{mode}.sha256").write_text(digest.hexdigest() + "\n")
        subprocess.run(["blood", "pkg", "fetch"], cwd=work, check=True)
        result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                                env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}, cwd=work, stdout=subprocess.PIPE)
        (reports / f"{mode}.json").write_bytes(result.stdout)
        result.check_returncode()
        verify(json.loads(result.stdout), expected, mode)
        print(f"Fresh {mode} executions in the isolated SQL suite {len(expected)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--reports", type=Path)
    parser.add_argument("--mode", action="append", choices=["release", "asan", "ubsan", "tsan"])
    args = parser.parse_args()
    before = baseline()
    sources = named_sources()
    rows = reconcile(before, sources)
    output = ledger(rows)
    if args.write:
        LEDGER.write_text(output, encoding="utf-8")
    if LEDGER.read_text(encoding="utf-8") != output:
        raise SystemExit("SQL replacements changed. Review mappings before using --write.")
    print(f"{len(rows)} replacements, {len(before)-len(rows)} original SQL bodies retained.")
    for name, n in sorted(Counter(v[0] for v in rows.values()).items()):
        print(n, name)
    if args.mode and not args.reports:
        parser.error("--mode requires --reports")
    if args.reports:
        args.reports.mkdir(parents=True, exist_ok=False)
        for mode in args.mode or ["release", "asan"]:
            execute(rows, mode, args.reports)


if __name__ == "__main__":
    main()
