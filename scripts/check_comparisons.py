"""Exercise the release comparison checks on fresh results and isolated bad copies."""

import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

from package import ROOT, check_comparisons

sys.path.insert(0, str(ROOT / "compatibility"))
from port_status import evidence_hash


def main():
    directory = ROOT / "compatibility/reports"
    source = evidence_hash()
    with (ROOT / "framework/polls").open("rb") as stream:
        binary = hashlib.file_digest(stream, "sha256").hexdigest()
    check_comparisons(directory, binary, source)

    with tempfile.TemporaryDirectory(prefix="briar-report-check-") as work:
        scratch = Path(work)
        for suite in ("comparison", "workercomparison", "comparison.admin", "comparison.contracts", "comparison.querydict"):
            shutil.copyfile(directory / f"{suite}.json", scratch / f"{suite}.json")
        check_comparisons(scratch, binary, source)

        def reject(name, contents, reason):
            path = scratch / f"{name}.json"
            original = path.read_bytes()
            path.write_bytes(contents)
            try:
                check_comparisons(scratch, binary, source)
            except SystemExit as exc:
                if reason not in str(exc):
                    raise RuntimeError(f"Unexpected rejection of {name}") from exc
            else:
                raise RuntimeError(f"Accepted invalid evidence in {name}")
            finally:
                path.write_bytes(original)

        standard = (scratch / "comparison.json").read_bytes()
        reject("workercomparison", standard, "worker profile")
        for name, field, value, reason in [
            ("comparison", "binary_sha256", "stale", "executable"),
            ("comparison", "source_sha256", "stale", "framework source"),
            ("comparison", "reports_sha256", {}, "Stale querydict"),
            ("workercomparison", "binary_sha256", "stale", "executable"),
            ("workercomparison", "workers", 0, "worker profile"),
            ("workercomparison", "concurrent_votes", 8, "worker profile"),
            ("workercomparison", "failures", ["failed"], "unsuccessful comparison"),
        ]:
            modified = json.loads((scratch / f"{name}.json").read_bytes())
            modified[field] = value
            reject(name, json.dumps(modified).encode(), reason)
        for suite in ("admin", "contracts", "querydict"):
            name = f"comparison.{suite}"
            reject(name, (scratch / f"{name}.json").read_bytes() + b"\n", f"Stale {suite}")
    print("PASS comparison evidence, executable, source, worker profiles and 11 negative checks")


if __name__ == "__main__":
    main()
