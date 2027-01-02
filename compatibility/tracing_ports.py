"""Replay three native diagnostic comparisons with a symbolized Blood child on Linux."""
import argparse
import re
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import urllib.request

import platform_ports as platform

opt = platform.opt
ports = platform.ports
ROOT = platform.ROOT
SOURCE = ROOT / "tracing"
DRIVER = SOURCE / "trace.py"
CHILD = SOURCE / "support/trace_entry.blood"
CASES = {
    "messages": "messages_tests.tests.AssertMessagesTest.test_method_frames_ignored_by_unittest",
    "json": "test_utils.tests.JSONEqualTests.test_method_frames_ignored_by_unittest",
    "lazy": "utils_tests.test_lazyobject.SimpleLazyObjectTestCase.test_trace",
}
PROBES = (*CASES, "nested")


def plan():
    """Only these SQLite-passing, pending methods may be paired by this overlay."""
    sources, inputs = opt.inputs("tracing")
    index = ports.port_index()
    entries, titles = {}, set()
    for path in sources:
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            match = opt.TITLE.match(line)
            if not match or not path.name.endswith("_tests.blood") or match[1] in titles:
                raise ValueError(f"{path}:{i} invalid or duplicate title")
            titles.add(match[1])
            tag, _, label = match[1].partition(" ")
            if tag != "tracing":
                if tag in opt.RESERVED:
                    raise ValueError(f"{path}:{i} wrong suite")
                continue
            if (label not in CASES.values() or label in entries or
                    index.get(label, ("",))[0] != "pending"):
                raise ValueError(f"{path}:{i} invalid trace label {label}")
            entries[label] = (path.name, i)
    if sorted(entries) != sorted(CASES.values()):
        raise ValueError("Missing or unexpected tracing cases")
    digest = hashlib.sha256()
    digest.update(ports.evidence_hash().encode())
    dependencies = [
        *inputs.values(), Path(__file__).resolve(), DRIVER, CHILD, Path(platform.__file__).resolve(),
        Path(opt.__file__).resolve(), ports.HOME / "port_status.py", ports.HOME / "runtime_sqlite.py",
        ports.HOME / "uv.lock", ports.HOME / "pyproject.toml", ROOT / "scripts/replay_settings.py",
        ROOT / "scripts/replay_skips.py", ports.FILES / "django-runtime.csv", ports.FILES / "django-tests.csv",
    ]
    for path in sorted(dependencies):
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Expected regular file {path}")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return entries, dict(source_sha256=digest.hexdigest(), methods=sorted(entries),
                         native_tests=sorted("briar." + name for name in titles),
                         release_passed=len(titles), asan_passed=len(titles), python_passed=len(entries),
                         observer="GDB Python, native DWARF", django="5.2.20")


def validate_reference(rows):
    actual = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in rows)
    if actual != sorted((label, label, "passed") for label in CASES.values()):
        raise ValueError("Expected one passing original for each traceback or live local")


def validate_observations(data):
    """Check the raw observer output against the independently filtered Blood results."""
    if set(data) != set(PROBES):
        raise ValueError("Incomplete native trace events")
    for probe, entry in data.items():
        events, rows = entry["raw"], entry["result"]
        if len(events) != (2 if probe == "lazy" else 1):
            raise ValueError("Incorrect number of observations")
        for frames in events:
            if len(frames) < 2:
                raise ValueError("Missing native frames")
            for name, file, line, receiver in frames:
                if not name.startswith("briar.") or file not in ("trace_api.blood", "trace_cases.blood"):
                    raise ValueError("Unrecognized native frame")
                if not 0 < int(line) <= len((SOURCE / file).read_text(encoding="utf-8").splitlines()):
                    raise ValueError("Invalid native source line")
            if frames[0][1] != "trace_api.blood" or any(f[1] != "trace_cases.blood" for f in frames[1:]):
                raise ValueError("Invalid helper boundary")
        if probe == "lazy":
            first, second = [e[1] for e in events]
            if any(frame[0] != "briar.lazy_wrap" or frame[3] != "LazyObject_Option_i64_Option_i64"
                   for frame in (first, second)):
                raise ValueError("Missing live lazy receiver")
            if rows != [["observed", first[0], first[3]], ["previous", first[0], first[3]],
                        ["previous", second[0], second[3]]]:
                raise ValueError("Incorrect trace forwarding or restoration")
        else:
            frames = events[0]
            leaf = "briar.traced_messages" if probe == "messages" else "briar.traced_json_equal"
            if frames[0][0] != leaf or any(len(row) != 4 or not row[0] for row in rows):
                raise ValueError("Missing captured assertion")
            if [r[1:] for r in rows] != [frame[:3] for frame in reversed(frames[1:])]:
                raise ValueError("Traceback did not preserve the application frames")
            if probe == "nested":
                if [r[1] for r in rows] != ["briar.nested_trace", "briar.nested_json"]:
                    raise ValueError("Lost an application helper")
            else:
                owner = "MessageTraceCase" if probe == "messages" else "JsonTraceCase"
                if len(rows) != 1 or rows[0][1] != f"briar.{owner}.test_method_frames_ignored_by_unittest":
                    raise ValueError("Wrong catch frame")


def audit():
    entries, expected = plan()
    report = json.loads(opt.report("tracing").read_bytes())
    observations = report.pop("observations", {})
    if report != expected or set(observations) != set(ports.PRIMARY):
        raise ValueError("Stale or incomplete tracing evidence")
    for data in observations.values():
        validate_observations(data)
    return entries


def run(archive, work, reports):
    _, expected = plan()
    gdb = shutil.which("gdb")
    if not gdb:
        raise RuntimeError("The tracing adapter requires Linux GDB with Python")
    if not archive:
        lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
        sdist = next(p for p in lock["package"] if p["name"] == "django")["sdist"]
        archive = work / "django.tar.gz"
        with urllib.request.urlopen(sdist["url"], timeout=45) as response:
            archive.write_bytes(response.read(sdist["size"] + 1))
    reference = work / "reference"
    reference.mkdir()
    rows, reasons = opt.replay_skips.run(archive, reference, sorted(CASES.values()))
    if reasons:
        raise ValueError("Unexpected original skip")
    validate_reference(rows)
    reports.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(reference / "results.csv", reports / "results.csv")
    native = platform.prepare("tracing", work)
    for path in (CHILD, DRIVER):
        shutil.copyfile(path, native / path.name)
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1", BRIAR_TRACE_GDB=gdb)
    platform.check(native, env)
    observations = {}
    for mode in ports.PRIMARY:
        folder = reports / mode
        for probe in PROBES:
            (folder / probe).mkdir(parents=True, exist_ok=False)
        env["BRIAR_TRACE_REPORTS"] = str(folder)
        subprocess.run(["blood", "build", "--frozen", "trace_entry.main", "--" + mode,
                        "--symbols", "-o", "trace-case"], cwd=native, env=env, check=True)
        with (reports / (mode + ".json")).open("wb") as stream:
            subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                           cwd=native, env=env, stdout=stream, check=True)
        data = {probe: {key: json.loads((folder / probe / (key + ".json")).read_bytes())
                        for key in ("raw", "result")} for probe in PROBES}
        validate_observations(data)
        observations[mode] = data
    opt.verify_native(reports, expected["native_tests"])
    if plan()[1] != expected:
        raise ValueError("Tracing source changed during verification")
    report = dict(expected, observations=observations)
    opt.report("tracing").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("tracing", len(CASES), "methods and", len(expected["native_tests"]), "native cases in both modes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-tracing-") as tmp:
        work = Path(tmp)
        run(args.archive, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
