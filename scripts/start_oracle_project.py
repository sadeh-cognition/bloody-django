"""Scaffold a new Briar site with the native Oracle API in its vendored package."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from oracle import build


def create(target, polls, sdk):
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        project = Path(tmp) / "project"
        subprocess.run([polls, "startproject", project], check=True, cwd=polls.parent, timeout=60)
        vendor = project / "vendor/briar"
        manifest = vendor / "package.blood"
        content = manifest.read_text()
        symbols = '"briar_ora_open","briar_ora_dispose","briar_ora_run","briar_ora_end"'
        libs = '"briar_oracle","dl","pthread"'
        for key, value in (("symbols: [", symbols), ("linux: Link { libs: [", libs)):
            if content.count(key) != 1:
                raise ValueError(f"Unexpected manifest format for {key}")
            content = content.replace(key, key + value + ", ")
        manifest.write_text(content)
        # Blood private declarations share the package namespace. Preserve
        # the public OCI quoting API and give the old CLI predicate its own name.
        cli = vendor / "oracle_client.blood"
        content = cli.read_text()
        if "priv fn oracle_identifier(" not in content or content.count("oracle_identifier(") != 5:
            raise ValueError("Check CLI helper names before combining Oracle sources")
        cli.write_text(content.replace("oracle_identifier(", "oracle_cli_identifier("))
        for source in sorted((ROOT / "oracle").glob("*.blood")):
            if source.name == "package.blood" or source.name.endswith("_tests.blood"):
                continue
            destination = vendor / ("oci_" + source.name)
            if destination.exists():
                raise FileExistsError(destination)
            shutil.copyfile(source, destination)
        build.build(vendor, sdk)
        # Calling the public OracleApi service needs the consumer's FFI declaration.
        package = project / "app/package.blood"
        contents = package.read_text()
        if contents.count("Package {") != 1 or "ffi: Ffi" in contents:
            raise ValueError("Unexpected application manifest")
        package.write_text(contents.replace("Package {", "Package {\n    ffi: Ffi {}"))
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        project.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--sdk", type=Path, help="Oracle client SDK, defaults to ORACLE_HOME")
    parser.add_argument("--polls", type=Path, default=ROOT / "framework/polls")
    opts = parser.parse_args()
    create(opts.target.absolute(), opts.polls.resolve(), opts.sdk)
