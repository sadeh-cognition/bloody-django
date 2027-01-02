"""Cross-read fixture streams with Python's standard codecs and the Blood public API."""
import bz2
import lzma
from pathlib import Path
import random
import subprocess
import tempfile

from check_storage import copy_framework

PROBE = """namespace probe

pub fn main() -> u8 fails { std.sys.IoError,briar.FixtureError } {
    provide { std.sys.Host } {
        for entry in std.sys.Fs.list("cases")? {
            let path = std.path.join("cases",entry.name)
            let raw = std.sys.Fs.read_regular_bounded_nofollow(path,1048576)?
            let kind = briar.detect_fixture_compression(entry.name)
            let plain = briar.fixture_transform(kind,raw.view_of(),1048576,false)?
            let output = briar.fixture_transform(kind,plain,1048576,true)?
            std.sys.Fs.write(std.path.join("results",entry.name),output)?
        }
        0
    }
}
"""


def run(root):
    copy_framework(root)
    (root / "fixture_probe.blood").write_text(PROBE)
    (root / "cases").mkdir()
    (root / "results").mkdir()
    subprocess.run(["blood", "build", "--frozen", "--asan", "probe.main", "-o", "probe"], cwd=root, check=True)
    data = [b"", b"[]", "東京 ∕ café 😀".encode(), bytes(range(256)),
            b"abcd" * 32768, random.Random(520).randbytes(8191)]
    expected = {}
    for i, plain in enumerate(data):
        for suffix, payload in (("bz2", bz2.compress(plain)), ("xz", lzma.compress(plain)),
                                ("lzma", lzma.compress(plain, format=lzma.FORMAT_ALONE))):
            name = f"sample-{i}.json.{suffix}"
            (root / "cases" / name).write_bytes(payload)
            expected[name] = plain
    subprocess.run(["./probe"], cwd=root, check=True, timeout=120)
    for name, plain in expected.items():
        decoder = bz2 if name.endswith(".bz2") else lzma
        with decoder.open(root / "results" / name, "rb") as stream:
            if stream.read(len(plain) + 1) != plain:
                raise ValueError(f"Fixture round trip failed for {name}")
    print(f"Matched {len(expected)} Python to Blood to Python fixture streams.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="briar-codec-") as directory:
        run(Path(directory) / "probe-source")
