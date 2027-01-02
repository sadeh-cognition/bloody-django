"""Build a separate Polls executable with the reviewed rescue-thread change and isolated caches."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import build_worker_std as runtime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import port_status as ports


def store_digest(store):
    manifest = hashlib.sha256()
    for path in sorted(store.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in the isolated store: {path}")
        if path.is_file():
            manifest.update(path.relative_to(store).as_posix().encode() + b"\0")
            manifest.update(bytes.fromhex(runtime.digest(path)))
    return manifest.hexdigest()


def validate_store(directory):
    receipt = json.loads((directory / "build.json").read_bytes())
    store = directory / "std-store"
    if receipt != dict(compiler=runtime.VERSION, source=runtime.SOURCE, archive_sha256=runtime.ARCHIVE_HASH,
                       patch_sha256=runtime.PATCH_HASH, patched_files=runtime.EXPECTED,
                       sysroot_sha256=runtime.digest(store / "sysroot.k2")):
        raise ValueError("Isolated standard library receipt changed")
    for path, digest in runtime.EXPECTED.items():
        if runtime.digest(directory / "blood-0.0.26" / path) != digest:
            raise ValueError("Patched standard library input changed")
    return receipt, store_digest(store)


def build(directory, archive):
    if directory.is_relative_to(ROOT):
        raise ValueError("Choose a fresh workspace outside the repository")
    directory.mkdir(mode=0o700)
    isolated, app = directory / "runtime", directory / "app"
    runtime.build(isolated, archive)
    receipt, store_hash = validate_store(isolated)
    original = ports.evidence_hash()
    app.mkdir()
    for path in [*ports.FRAMEWORK.glob("*.blood"), ports.FRAMEWORK / "package.lock",
                 ports.FRAMEWORK / "native/libsodium.so", ports.FRAMEWORK / "native/libbriar_crypto.so",
                 ports.FRAMEWORK / "blood-lint.json", ports.FRAMEWORK / "fixtures/common-passwords.txt.gz",
                 *(ports.FRAMEWORK / "starter").glob("*.in")]:
        target = app / path.relative_to(ports.FRAMEWORK)
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, target)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("BLOOD_", "BRIAR_"))}
    env.update(BLOOD_STD_STORE=str(isolated / "std-store"), BLOOD_CACHE_DIR=str(directory / "cache"),
               BLOOD_JOBS="2", BLOOD_THREADS="2", BLOOD_NO_VERDICT_CACHE="1")
    subprocess.run(["blood", "pkg", "fetch"], cwd=app, env=env, check=True)
    symbols = subprocess.check_output(["blood", "show", "std.rt.pool_rescue_publish_snap",
                                       "std.rt.pool_rescue_loop"], cwd=app, env=env, text=True)
    if "pool_rescue_publish_snap(page)" not in symbols or "rt_alloc(std.mem.size_of<std.sys.TelemetrySnapshot>()" in symbols:
        raise ValueError("Application does not load the intended pool implementation")
    (directory / "mounted-source.txt").write_text(symbols)
    candidate = directory / "polls"
    subprocess.run(["blood", "build", "--frozen", "-o", candidate], cwd=app, env=env, check=True)
    if original != ports.evidence_hash() or ports.evidence_hash(app) != original:
        raise ValueError("Application changed during the worker build")
    if validate_store(isolated) != (receipt, store_hash):
        raise ValueError("Standard library changed during the worker build")
    digest = runtime.digest(candidate)
    metadata = dict(runtime=receipt, store_sha256=store_hash, source_sha256=original, binary_sha256=digest)
    (directory / "candidate.json").write_text(json.dumps(metadata, indent=2) + "\n")
    (directory / "polls.sha256").write_text(digest + "  polls\n")
    print(f"Built {candidate} with digest {digest}. This receipt grants no deployment approval.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact Blood 0.0.26 source archive")
    args = parser.parse_args()
    build(args.work.resolve(), args.archive.resolve() if args.archive else None)
