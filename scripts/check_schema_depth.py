"""Replay schema transitions on SQLite in private copies of the production sources."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

import check_query_depth as query


def run(folder):
    folder.mkdir(mode=0o700)
    src = query.SUITES / "schema_probes.blood"
    names = ["briar." + name for name in re.findall(r'^test "(schema depth [^"]+)"', src.read_text(), re.M)]
    if len(names) != 4 or len(set(names)) != 4:
        raise ValueError("Check the four SQLite schema probes")
    with tempfile.TemporaryDirectory(prefix="briar-schema-") as directory:
        work = Path(directory)
        probe, _, _ = query.stage(work, False)
        probe.unlink()
        local = work / src.name
        shutil.copyfile(src, local)
        manifest = hashlib.sha256()
        for path in sorted(work.rglob("*")):
            if path.is_file():
                manifest.update(path.relative_to(work).as_posix().encode() + b"\0")
                manifest.update(path.read_bytes() + b"\0")
        records = [query.run(local, names, mode, {}, folder, "schema") for mode in ("release", "asan")]
        data = dict(tests=names, inputs_sha256=manifest.hexdigest(), runs=records, parity_credit=0)
        (folder / "schema-verified.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    run(parser.parse_args().reports.resolve())
