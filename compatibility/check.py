"""Run all local compatibility checks, returning a nonzero exit code for any failure."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from compare import BLOOD, HOME, sha256
from port_status import evidence_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", type=Path, default=BLOOD)
    parser.add_argument("--framework", type=Path, default=HOME.parent / "framework")
    parser.add_argument("--self-test", action="store_true", help="Validate Django fixtures and driver only")
    parser.add_argument("--upstream", action="store_true", help="Also run the pinned upstream sample")
    parser.add_argument(
        "--report", type=Path, help="Write the HTTP report here and related reports alongside it"
    )
    args = parser.parse_args()
    if not args.self_test and not args.blood.is_file():
        parser.error(f"Build the Blood app first. Missing executable {args.blood}")
    publish = args.report is not None and not args.self_test
    if publish:
        binary = sha256(args.blood)
        source = evidence_hash(args.framework)
    common = ["--self-test"] if args.self_test else ["--blood", str(args.blood.resolve())]

    def report_path(suite):
        return args.report.with_name(f"{args.report.stem}.{suite}.json") if suite else args.report

    def report(suite=None):
        return ["--report", str(report_path(suite))] if args.report else []

    command_sets = [("querydict.py", common + report("querydict")), ("compare.py", common + report())]
    if not args.self_test:
        command_sets.append(("admin_checks.py", common + report("admin")))
        command_sets.append(("contracts.py", ["--framework", str(args.framework), *report("contracts")]))
    if args.upstream:
        command_sets.append(("upstream.py", []))
    failed = []
    for script, flags in command_sets:
        print(f"Running {script}", flush=True)
        result = subprocess.run([sys.executable, str(HOME / script), *flags], check=False)
        if result.returncode:
            failed.append(script)
    if failed:
        print("Failed checks:", ", ".join(failed), file=sys.stderr)
    elif publish:
        # Keep the original three sibling report schemas. Only the complete
        # suite can bind those exact files to the HTTP run and framework.
        report_data = json.loads(args.report.read_text())
        if binary != report_data.get("binary_sha256") or binary != sha256(args.blood):
            raise SystemExit("Polls executable changed during the comparison suite")
        if source != evidence_hash(args.framework):
            raise SystemExit("Framework source changed during the comparison suite")
        report_data["source_sha256"] = source
        report_data["reports_sha256"] = {
            suite: sha256(report_path(suite)) for suite in ("querydict", "admin", "contracts")
        }
        args.report.write_text(json.dumps(report_data, indent=2) + "\n")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
