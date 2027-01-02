"""Cross-check Django MultiValueDict protocol 4 and 5 in a disposable workspace."""
import io
import json
import pickle
from pathlib import Path
import random
import subprocess
import tempfile

from django.utils.datastructures import MultiValueDict

from check_storage import copy_framework

PROBE = """namespace probe

pub fn main() -> u8 fails { std.sys.IoError,briar.MultiValueCodecError,briar.PickleError } {
    provide { std.sys.Host } {
        let data = briar.PickleValue.Mapping([("users",briar.PickleValue.List([
            briar.PickleValue.Text("東京"),briar.PickleValue.Bool(false),briar.PickleValue.Null])),
            ("enabled",briar.PickleValue.Bool(true))])
        std.sys.Fs.write("state4",briar.pickle_dumps(data,4)?)?
        std.sys.Fs.write("state5",briar.pickle_dumps(data,5)?)?
        let example: Vec<str> = ["東京😀","café","tabs\\\\\\tand\\nlines","", "🧪"]
        let wrapped = briar.LazyObject.wrap(example)
        for i in 0..6 {
            let frame = wrapped.pickle("auth.sample",i.to_u8())?
            std.sys.Fs.write("lazy$i",frame)?
        }
        for entry in std.sys.Fs.list("cases")? {
            let path = std.path.join("cases",entry.name)
            let raw = std.sys.Fs.read_regular_bounded_nofollow(path,65535)?
            let d = briar.MultiValueDict.unpickle(raw)?
            let body = d.pickle(raw.byte(1))?
            std.sys.Fs.write(std.path.join("results",entry.name),body)?
        }
        0
    }
}
"""


class OnlyMapping(pickle.Unpickler):
    # Only read the test process's own output from a private temporary directory.
    def find_class(self, module, name):
        if (module, name) != ("django.utils.datastructures", "MultiValueDict"):
            raise ValueError(module, name)
        return MultiValueDict


def examples():
    yield from ({}, {"a": ["1", "2"], "b": ["3"]}, {"a": []}, {"a": ["1"], "k": []},
                {"a": ["a"]}, {"first": [], "last": ["x"]}, {str(i): [str(i)] for i in range(310)})
    shared = ["first", "last"]
    yield {"a": shared, "b": shared}
    empty = []
    yield {"a": empty, "b": empty}
    for size in (999, 1000, 1001, 2001):
        yield {"k": ["x"] * size}
        yield {str(i): ["1"] for i in range(size)}
    randomizer = random.Random(1205)
    options = ["one", "two", "☂", "東京", "Å" * 140, "\x00", ""]
    for _ in range(200):
        yield {f"key{i}": randomizer.choices(options, k=randomizer.randrange(8))
               for i in range(randomizer.randrange(20))}


def run(root):
    copy_framework(root)
    (root / "multivalue_probe.blood").write_text(PROBE)
    (root / "cases").mkdir()
    (root / "results").mkdir()
    subprocess.run(["blood", "build", "--frozen", "--asan", "probe.main", "-o", "probe"], cwd=root, check=True)
    expected = {}
    for protocol in (4, 5):
        for i, example in enumerate(examples()):
            name = f"{protocol}-{i}"
            expected[name] = list(example.items())
            payload = pickle.dumps(MultiValueDict(example), protocol=protocol)
            (root / "cases" / name).write_bytes(payload)
    subprocess.run(["./probe"], cwd=root, check=True)
    for protocol in (4, 5):
        raw = (root / f"state{protocol}").read_bytes()
        value = OnlyMapping(io.BytesIO(raw)).load()
        if raw[:2] != bytes([128, protocol]) or value != {"users": ["東京", False, None], "enabled": True}:
            raise ValueError(f"Data-only protocol {protocol} export mismatch")
    print("Both data-only exports matched CPython")
    for protocol in range(6):
        raw = (root / f"lazy{protocol}").read_bytes()
        value = OnlyMapping(io.BytesIO(raw)).load()
        prefix = [b"(d", b"}"][protocol] if protocol < 2 else bytes([128, protocol])
        if (not raw.startswith(prefix) or type(value) is not dict or set(value) != {"schema", "state"}
                or value["schema"] != "auth.sample"
                or json.loads(value["state"]) != ["東京😀", "café", "tabs\\\tand\nlines", "", "🧪"]):
            raise ValueError(f"Data-only lazy snapshot mismatch at protocol {protocol}")
    print("All 6 lazy object snapshots matched CPython")
    for name, entries in expected.items():
        raw = (root / "results" / name).read_bytes()
        value = OnlyMapping(io.BytesIO(raw)).load()
        if type(value) is not MultiValueDict or list(value.lists()) != entries or raw[:2] != bytes([128, int(name[0])]):
            raise ValueError(f"MultiValueDict mismatch for {name}")
    print(f"{len(expected)} Django → Blood → Django MultiValueDict round trips matched on protocols 4 and 5")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="briar-multivalue-") as directory:
        run(Path(directory) / "framework")
