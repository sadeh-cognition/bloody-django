"""Verify the checksum and test a standalone unpacked release on Linux."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile


def main():
    package = Path(sys.argv[1]).resolve()
    checksum = package.with_name(package.name + ".sha256").read_text().split()[0]
    with package.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise SystemExit("Package checksum mismatch")
        stream.seek(0)
        with tempfile.TemporaryDirectory(prefix="briar-release-") as work:
            with tarfile.open(fileobj=stream) as archive:
                if len(set(archive.getnames())) != len(archive.getnames()):
                    raise SystemExit("Duplicate file in this bundle")
                if any(not entry.isfile() for entry in archive):
                    raise SystemExit("Expected only regular files in this bundle")
                archive.extractall(work, filter="data")
            root, = Path(work).iterdir()
            subprocess.run([sys.executable, "scripts/package.py", "--verify-only"], cwd=root, check=True)
            subprocess.run([sys.executable, "scripts/check_comparisons.py"], cwd=root, check=True)
            subprocess.run([sys.executable, "scripts/test_workload.py"], cwd=root, check=True)
            subprocess.run(["./polls", "help"], cwd=root / "framework", check=True)
            subprocess.run([sys.executable, "scripts/check_apps.py", *sys.argv[2:]], cwd=root, check=True)
    print("Verified archive checksum and isolated application startup")


if __name__ == "__main__":
    main()
