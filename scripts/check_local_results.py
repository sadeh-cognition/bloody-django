"""Reconcile both stored local profiles without claiming to rerun either executable."""
import argparse
from pathlib import Path
import re

from qualify_local import builder, read, require, summarize


def verify(folder):
    source = builder.ports.evidence_hash()
    profiles = []
    for key in ("stock", "patched"):
        path = folder / key
        saved = read(path, "qualification")
        binary = saved["binary_sha256"]
        require(re.fullmatch("[a-f0-9]{64}", binary), "executable digest")
        checked = summarize(path, path, binary, source, saved["previous_sha256"], key == "patched",
                            writers=True, soak=key == "stock")
        require(checked == saved, f"{key} qualification summary")
        profiles.append(saved)
    stock, patched = profiles
    require(stock["previous_sha256"] == patched["previous_sha256"] and
            stock["binary_sha256"] != patched["binary_sha256"], "isolated build identities")
    meta = read(folder / "patched", "candidate")
    rt = builder.runtime
    require(meta["binary_sha256"] == patched["binary_sha256"] and meta["source_sha256"] == source and
            re.fullmatch("[a-f0-9]{64}", meta["store_sha256"]) and
            re.fullmatch("[a-f0-9]{64}", meta["runtime"]["sysroot_sha256"]), "patch receipt")
    require(meta["runtime"] == dict(compiler=rt.VERSION, source=rt.SOURCE, archive_sha256=rt.ARCHIVE_HASH,
                                    patch_sha256=rt.PATCH_HASH, patched_files=rt.EXPECTED,
                                    sysroot_sha256=meta["runtime"]["sysroot_sha256"]),
            "runtime source and patch")
    return profiles


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Local evidence directory with stock and patched reports")
    args = parser.parse_args()
    verify(args.folder)
    print("Both local records agree with their sources and results. External approval remains pending.")
