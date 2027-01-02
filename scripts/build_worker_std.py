"""Build an isolated Blood 0.0.26 standard library for the rescue-thread experiment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import urllib.request

VERSION = "blood 0.0.26 (#9278c48e, store vintage #33f2e756)"
SOURCE = "https://codeload.github.com/anomalyco/blood/tar.gz/refs/tags/v0.0.26"
ARCHIVE_HASH = "9f8c3d6cc20dab58c10172449c97c37328db9f6a08522da2ee43ab48b96d862b"
PATCH = Path(__file__).resolve().with_name("blood-0.0.26-rescue.patch")
PATCH_HASH = "acff5c150483828b3183d2819b291720d583ce6632c878f81cc497061fecd0e6"
EXPECTED = {
    "std/rt/sync.blood": "a0b336f96befb80b5b6eec8cd314a6dc245891ce4c4bb7ef719eb083299eeee6",
    "std/rt/sync_tests.blood": "cb6bd6b32d3d5763335e36b26cbe0dee106feb2b21cc881bdb16d77cd6d7d628",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(work, archive):
    work.mkdir(mode=0o700, exist_ok=False)
    env = {**os.environ, "BLOOD_JOBS": "2", "BLOOD_THREADS": "2",
           "BLOOD_CACHE_DIR": str(work / "cache"), "BLOOD_NO_VERDICT_CACHE": "1"}
    env.pop("BLOOD_STD_STORE", None)
    env.pop("BLOOD_STD_SNAPSHOT", None)
    compiler = subprocess.check_output(["blood", "--version"], env=env, text=True, cwd=work).strip()
    if compiler != VERSION:
        raise RuntimeError(f"Expected {VERSION}, got {compiler}")
    patch = PATCH.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(patch).hexdigest() != PATCH_HASH:
        raise ValueError("Unexpected patch")
    if archive is None:
        archive = work / "blood-v0.0.26.tar.gz"
        with urllib.request.urlopen(SOURCE, timeout=180) as response:
            archive.write_bytes(response.read(64 * 1024 * 1024))
    if digest(archive) != ARCHIVE_HASH:
        raise ValueError("Unexpected upstream archive")
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(work, filter="data")
    checkout = work / "blood-0.0.26"
    subprocess.run(["git", "apply", "--no-index", "-"], cwd=checkout, input=patch, check=True)
    for name, expected in EXPECTED.items():
        if digest(checkout / name) != expected:
            raise ValueError(f"Unexpected patched source {name}")
    store = work / "std-store"
    subprocess.run(["blood", "build", "--std-store", store], cwd=checkout, env=env, check=True)
    probe = work / "probe"
    probe.mkdir()
    (probe / "package.blood").write_text('Package { name: "checkstore"\n version: "0.1.0" }\n')
    (probe / "main.blood").write_text("namespace checkstore\npub fn ok() -> bool { true }\n")
    shown = subprocess.check_output(["blood", "show", "std.rt.pool_rescue_publish_snap",
                                     "std.rt.pool_rescue_loop"], cwd=probe,
                                    env={**env, "BLOOD_STD_STORE": str(store)}, text=True)
    if "pool_rescue_publish_snap(page)" not in shown or "rt_alloc(std.mem.size_of<std.sys.TelemetrySnapshot>()" in shown:
        raise RuntimeError("The test package did not load the patched runtime")
    (work / "mounted-source.txt").write_text(shown)
    receipt = {"compiler": compiler, "source": SOURCE, "archive_sha256": ARCHIVE_HASH,
               "patch_sha256": PATCH_HASH, "patched_files": EXPECTED,
               "sysroot_sha256": digest(store / "sysroot.k2")}
    (work / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(store)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="new directory outside the repository")
    parser.add_argument("--archive", type=Path, help="local copy of the exact upstream archive")
    args = parser.parse_args()
    build(args.work.resolve(), args.archive.resolve() if args.archive else None)


if __name__ == "__main__":
    main()
