r"""Replay a filesystem-loader test natively on Windows, or verify its receipt.

Run with CPython 3.12+ on Windows, from a checkout with compatibility/uv.lock:
    python -I -B scripts/windows_paths.py --work C:\Temp\new-receipt
Provide --archive django.tar.gz and --wheels DIRECTORY for offline replay.
On any host: python -I -B scripts/windows_paths.py --validate new-receipt

Validation checks the pinned inputs, runtime, test identity, outcomes and logs
for consistency. A receipt is not a signature or a replacement for rerunning
the original test on a trusted Windows worker.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
CASE = "template_tests.test_loaders.FileSystemLoaderTests.test_case_sensitivity"
CASES = (CASE,)
DEPENDENCIES = ("asgiref", "sqlparse", "tzdata")
TEST_SHA = "8e30450c6891aff9a4e525625b61fed5478b0c8208aeb0de426e0b8d91ee4e83"


def _inputs():
    lock = tomllib.loads((ROOT / "compatibility/uv.lock").read_text(encoding="utf-8"))
    packages = {p["name"]: p for p in lock["package"]}
    if packages["django"]["version"] != "5.2.20":
        raise ValueError("This runner expects the Django 5.2.20 test suite")
    inputs = {"django": packages["django"]["sdist"]}
    for name in DEPENDENCIES:
        wheel, = packages[name]["wheels"]
        if not wheel["url"].endswith("-none-any.whl"):
            raise ValueError(f"{name} must be a pure Python wheel")
        inputs[name] = wheel
    return inputs


def _verified(path, dest, item):
    if path is None:
        with urllib.request.urlopen(item["url"], timeout=90) as response:
            data = response.read(item["size"] + 1)
    else:
        with Path(path).open("rb") as stream:
            data = stream.read(item["size"] + 1)
    if len(data) != item["size"] or "sha256:" + hashlib.sha256(data).hexdigest() != item["hash"]:
        raise ValueError(f"Incorrect source or dependency archive: {item['url']}")
    dest.write_bytes(data)
    return dest


def _unpack(root, archive, wheels):
    inputs = _inputs()
    sdist = _verified(archive, root / "django.tar.gz", inputs["django"])
    with tarfile.open(sdist, "r:gz") as source:
        source.extractall(root, filter="data")
    for name in DEPENDENCIES:
        item = inputs[name]
        filename = item["url"].rsplit("/", 1)[-1]
        local = None if wheels is None else Path(wheels) / filename
        with zipfile.ZipFile(_verified(local, root / filename, item)) as wheel:
            wheel.extractall(root / "packages")
    return root / "django-5.2.20"


_PROBE = r"""
import django, hashlib, importlib.metadata, json, os, sys
from pathlib import Path
assert Path(django.__file__).resolve().parent == Path.cwd().parent / "django"
print(json.dumps({
    "platform": sys.platform, "os": os.name, "implementation": sys.implementation.name,
    "python": list(sys.version_info[:3]), "django": django.get_version(),
    "test_sha256": hashlib.sha256(Path("template_tests/test_loaders.py").read_bytes()).hexdigest(),
    "wheels": {n: importlib.metadata.version(n) for n in ("asgiref", "sqlparse", "tzdata")},
    "path_module": os.path.__name__,
    "normcase": os.path.normcase("/TEST"), "normpath": os.path.normpath("/test"),
    "skip_unless": os.path.normcase("/TEST") == os.path.normpath("/test"),
}))
"""
_OK_LINE = f"test_case_sensitivity ({CASE}) ... ok"
_TIMING = re.compile(r"Ran 1 test in [0-9]+(?:\.[0-9]+)?s")
_LOG = ("results.csv", "reasons.json", "replay.log")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _normalized(path):
    return _sha(Path(path).read_bytes().replace(b"\r\n", b"\n"))


def _receipt(work):
    return {
        "schema": 1,
        "method": CASE,
        "archives": {n: item["hash"] for n, item in _inputs().items()},
        "settings_sha256": {
            name: _normalized(ROOT / name) for name in
            ("scripts/replay_settings.py", "compatibility/runtime_sqlite.py")
        },
        "artifacts_sha256": {name: _normalized(work / name) for name in _LOG},
    }


def _write_log(output, path):
    # Only export the public, fixed-format success lines. The verbose upstream
    # runner can include absolute source paths and nonportable directory names.
    lines = [line for line in output.splitlines()
             if line == _OK_LINE or line == "OK" or _TIMING.fullmatch(line)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def validate(work):
    """Read-only consistency check for a Windows receipt, also usable on Linux."""
    work = Path(work)
    evidence = json.loads((work / "probe.json").read_bytes())
    probe = evidence.pop("runtime")
    if evidence != _receipt(work):
        raise ValueError("Receipt does not match the pinned inputs and result files")
    version = probe.pop("python")
    if (not isinstance(version, list) or len(version) != 3 or
            not all(type(v) is int and 0 <= v < 1000 for v in version)
            or version[0] != 3 or version[1] < 12):
        raise ValueError("Expected Python 3.12+")
    wheels = {n: _inputs()[n]["url"].rsplit("/", 1)[1].split("-")[1] for n in DEPENDENCIES}
    if probe.get("skip_unless") is not True or probe != {
            "platform": "win32", "os": "nt", "implementation": "cpython",
            "django": "5.2.20", "test_sha256": TEST_SHA, "wheels": wheels,
            "path_module": "ntpath", "normcase": "\\test", "normpath": "\\test", "skip_unless": True}:
        raise ValueError("Missing or unexpected Windows runtime, sources, or path semantics")
    rows = (work / "results.csv").read_text(encoding="utf-8").splitlines()
    if rows != ["runtime_name,defining_method,python", f"{CASE},{CASE},passed"]:
        raise ValueError("Expected exactly one successful test with matching runtime identity")
    if json.loads((work / "reasons.json").read_bytes()) != []:
        raise ValueError("Skipped Windows test")
    lines = (work / "replay.log").read_text(encoding="utf-8").splitlines()
    if len(lines) != 3 or lines[0] != _OK_LINE or not _TIMING.fullmatch(lines[1]) or lines[2] != "OK":
        raise ValueError("Missing successful unittest log")
    return CASES


def _run_original(root, django, work):
    env = {key: value for key, value in os.environ.items()
           if key.upper() in {"SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE"}}
    # Avoid user or system packages and bytecode generation. Keep all files
    # (including temp files created by the original runner) under this root.
    env.update(TEMP=str(root), TMP=str(root), HOME=str(root), USERPROFILE=str(root),
               PYTHONPATH=os.pathsep.join(map(str, (django, root / "packages", ROOT / "scripts",
                                                   ROOT / "compatibility"))),
               BRIAR_RUNTIME_CSV=str(work / "results.csv"),
               BRIAR_REASONS=str(work / "reasons.json"))
    command = [sys.executable, "-B", "-S", "-X", "utf8"]
    tests = django / "tests"
    runtime = json.loads(subprocess.check_output([*command, "-c", _PROBE], env=env, cwd=tests, timeout=60))
    result = subprocess.run(
        [*command, "runtests.py", "--parallel=1", "--verbosity=2", "--settings=replay_settings", *CASES],
        env=env, cwd=tests, timeout=180, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(f"Windows Django replay failed:\n{result.stdout}")
    _write_log(result.stdout, work / "replay.log")
    evidence = {**_receipt(work), "runtime": runtime}
    (work / "probe.json").write_text(json.dumps(evidence, sort_keys=True, indent=2) + "\n",
                                     encoding="utf-8", newline="\n")
    return validate(work)


def run(work, archive=None, wheels=None):
    """Run on Windows only and export the four small receipt files."""
    if sys.platform != "win32" or os.name != "nt" or sys.implementation.name != "cpython" or sys.version_info < (3, 12):
        raise RuntimeError("Run with native Windows CPython 3.12+ or use --validate")
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="briar-wp-") as directory:
        root = Path(directory)
        django = _unpack(root, archive, wheels)
        return _run_original(root, django, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--work", type=Path, help="New directory for the four receipt files")
    mode.add_argument("--validate", type=Path, help="Check an existing receipt only")
    parser.add_argument("--archive", type=Path, help="Local copy of locked django-5.2.20.tar.gz")
    parser.add_argument("--wheels", type=Path, help="Directory with the three wheels from uv.lock")
    args = parser.parse_args()
    if args.validate is not None:
        validate(args.validate)
        print(f"Validated Windows Django receipt for {CASE}")
    else:
        run(args.work, args.archive, args.wheels)
        print(f"Windows Django test passed: {CASE}")
