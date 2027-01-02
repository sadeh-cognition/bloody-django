"""Compile the native Blood bridge against an installed Oracle OCI SDK."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent


def build(target: Path, home: Path | None = None, *, asan: bool = False) -> Path:
    if home is None:
        if not (value := os.environ.get("ORACLE_HOME")):
            raise ValueError("Provide the Oracle SDK directory or ORACLE_HOME")
        home = Path(value)
    include = next((p for p in (home / "rdbms/public", home / "sdk/include", home)
                    if (p / "oci.h").is_file()), None)
    if include is None:
        raise FileNotFoundError("Oracle Client SDK headers missing")
    destination = target / "native"
    destination.mkdir(parents=True, exist_ok=True)
    name = "libbriar_oracle.a"
    with tempfile.TemporaryDirectory(dir=target) as scratch:
        temp = Path(scratch)
        instrumentation = ["-fsanitize=address", "-g", "-fno-omit-frame-pointer"] if asan else []
        compiler = os.environ.get("BLOOD_CC", "clang") if asan else os.environ.get("CC", "cc")
        subprocess.run([compiler, "-std=gnu11", "-O2", "-fPIC", *instrumentation,
                        "-isystem", str(include), "-Wall", "-Wextra", "-Werror",
                        "-c", str(ROOT / "native/connection.c"), "-o", str(temp / "bridge.o")],
                       check=True)
        subprocess.run(["ar", "rcs", name, "bridge.o"], check=True, cwd=temp)
        (temp / name).replace(destination / name)
    return destination / name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--home", type=Path)
    parser.add_argument("--asan", action="store_true", help="use with blood test --asan")
    args = parser.parse_args()
    print(build(args.target.resolve(), args.home, asan=args.asan))
