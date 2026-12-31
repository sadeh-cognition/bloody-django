"""Run all local compatibility checks, returning a nonzero exit code for any failure."""

import argparse
import subprocess
import sys
from pathlib import Path

from compare import BLOOD, HOME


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
    common = ["--self-test"] if args.self_test else ["--blood", str(args.blood.resolve())]

    def report(suite=None):
        if args.report is None:
            return []
        filename = args.report
        if suite:
            filename = filename.with_name(f"{filename.stem}.{suite}.json")
        return ["--report", str(filename)]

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
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
