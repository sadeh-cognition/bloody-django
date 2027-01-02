"""Populate a fresh unprivileged sysroot from the pinned Ubuntu Noble amd64 debs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sysroot", type=Path)
    parser.add_argument("--packages", required=True, type=Path, help="Local directory for the .deb files")
    parser.add_argument("--download", action="store_true", help="Download missing archives from archive.ubuntu.com")
    opts = parser.parse_args()
    if os.getuid() == 0:
        parser.error("Use an ordinary unprivileged user")
    os.umask(0o077)
    opts.packages.mkdir(parents=True, exist_ok=True)
    opts.sysroot.mkdir(parents=True, exist_ok=False)
    lock = Path(__file__).with_name("ubuntu-noble-amd64.lock")
    for record in lock.read_text().splitlines():
        digest, url = record.split()
        if not url.startswith("https://archive.ubuntu.com/ubuntu/pool/"):
            raise ValueError(url)
        path = opts.packages / Path(url).name
        if not path.exists() and opts.download:
            with urlopen(url, timeout=60) as response:
                data = response.read(64 * 1024 * 1024)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"{path.name} checksum mismatch")
            with path.open("xb") as stream:
                stream.write(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{path.name} checksum mismatch")
        subprocess.run(["dpkg-deb", "-x", path, opts.sysroot], check=True)
        print(path.name, "OK")


if __name__ == "__main__":
    main()
