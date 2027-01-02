"""Replay four Django 5.2.20 feature-gated tests with real SQLite 3.34.1.

Use a fresh private --work directory. No system libraries are replaced.
The old SQLite build is only for isolated tests with trusted in-memory data.
Ubuntu 24.04, gcc, uv and /usr/bin/python3 with dynamic _sqlite3 are required.
Supply --archive, --sqlite-archive and UV_OFFLINE=1 for a cached run.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tomllib
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SQLITE_URL = "https://www.sqlite.org/2021/sqlite-amalgamation-3340100.zip"
SQLITE_SIZE = 2433624
SQLITE_SHA256 = "e0b1c0345fe4338b936e17da8e1bd88366cd210e576834546977f040c12a8f68"
# Published independently at https://sqlite.org/releaselog/3_34_1.html
SOURCE_SHA3 = "799a7be90651fc7296113b641a70b028c142d767b25af1d0a78f93dcf1a2bf20"
SOURCE_ID = "2021-01-20 14:10:07 10e20c0b43500cfb9bbc0eaa061c57514f715d87238f4d835880cd846b9ebd1f"
CASES = (
    "db_functions.json.test_json_array.JSONArrayNotSupportedTests.test_not_supported",
    "db_functions.json.test_json_object.JSONObjectNotSupportedTests.test_not_supported",
    "field_defaults.tests.DefaultTests.test_case_when_db_default_no_returning",
    "field_defaults.tests.DefaultTests.test_field_db_defaults_refresh",
)


def _verified(path, dest, url, size, digest):
    if path is None:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Incorrect downloaded archive: {url}")
        with dest.open("xb") as out:
            out.write(data)
        return dest
    path = Path(path).resolve()
    with path.open("rb") as stream:
        if path.stat().st_size != size or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Incorrect local archive: {path}")
    return path


def build(work, sqlite_archive=None):
    """Build the library in work/sqlite and return that directory."""
    work = Path(work).resolve()
    directory = work / "sqlite"
    directory.mkdir(mode=0o700, parents=True)
    source = _verified(sqlite_archive, work / "sqlite.zip", SQLITE_URL, SQLITE_SIZE, SQLITE_SHA256)
    with zipfile.ZipFile(source) as bundle:
        for name in ("sqlite3.c", "sqlite3.h"):
            data = bundle.read("sqlite-amalgamation-3340100/" + name)
            if name == "sqlite3.c" and hashlib.sha3_256(data).hexdigest() != SOURCE_SHA3:
                raise ValueError("sqlite3.c differs from SQLite's published SHA3-256")
            (directory / name).write_bytes(data)
    # Ubuntu's dynamic _sqlite3 module needs serialization and metadata symbols.
    # This release has neither RETURNING nor JSON functions by default.
    subprocess.run([
        "/usr/bin/gcc", "-fPIC", "-shared", "-O0", "-DSQLITE_ENABLE_DESERIALIZE",
        "-DSQLITE_ENABLE_COLUMN_METADATA", "-Wl,-soname,libsqlite3.so.0",
        "-o", "libsqlite3.so.0", "sqlite3.c", "-pthread", "-ldl", "-lm",
    ], cwd=directory, env={"PATH": "/usr/bin:/bin", "TMPDIR": str(directory)},
        check=True, timeout=180)
    (directory / "libsqlite3.so").symlink_to("libsqlite3.so.0")
    return directory


_PROBE = """
import django, json, os, sqlite3, sys
from pathlib import Path
from django.db import connection
os.environ['DJANGO_SETTINGS_MODULE'] = 'replay_settings'
django.setup()
connection.creation.create_test_db(verbosity=0, autoclobber=True)
db = sqlite3.connect(':memory:')
db.execute('CREATE TABLE probe (v INTEGER)')
def unsupported(sql):
    try:
        db.execute(sql)
    except sqlite3.OperationalError as error:
        return str(error)
    raise RuntimeError(f'Unexpected support for {sql}')
print(json.dumps({
    'sqlite': sqlite3.sqlite_version, 'python': sys.version.split()[0],
    'django': django.get_version(),
    'source_id': db.execute('SELECT sqlite_source_id()').fetchone()[0],
    'compile_options': [r[0] for r in db.execute('PRAGMA compile_options')],
    'library_loaded': str(Path(os.environ['LD_LIBRARY_PATH']) / 'libsqlite3.so.0')
                      in Path('/proc/self/maps').read_text(),
    'json_error': unsupported("SELECT json('{}')"),
    'returning_error': unsupported("INSERT INTO probe VALUES(1) RETURNING v"),
    'features': {key: getattr(connection.features, key) for key in (
        'supports_json_field', 'has_json_object_function',
        'can_return_columns_from_insert', 'supports_expression_defaults')},
}))
"""


def run(archive, work, sqlite_archive=None, python="/usr/bin/python3"):
    """Build, verify the backend and replay the four unmodified original tests."""
    work = Path(work).resolve()
    library = build(work, sqlite_archive)
    compat = ROOT / "compatibility"
    packages = {p["name"]: p for p in tomllib.loads((compat / "uv.lock").read_text())["package"]}
    if packages["django"]["version"] != "5.2.20":
        raise ValueError("This selection requires Django 5.2.20")
    dist = packages["django"]["sdist"]
    tarball = _verified(archive, work / "django.tar.gz", dist["url"], dist["size"],
                        dist["hash"].removeprefix("sha256:"))
    source = work / "source"
    source.mkdir(mode=0o700)
    with tarfile.open(tarball, "r:gz") as bundle:
        bundle.extractall(source, filter="data")
    django = source / "django-5.2.20"
    requirements = work / "requirements.txt"
    lines = []
    for name in ("asgiref", "sqlparse"):
        package = packages[name]
        hashes = " ".join("--hash=" + wheel["hash"] for wheel in package["wheels"])
        lines.append(f"{name}=={package['version']} {hashes}")
    requirements.write_text("\n".join(lines) + "\n")
    venv = work / "python"
    executable = venv / "bin/python"
    subprocess.run(["uv", "venv", "--no-managed-python", "--python", str(python), str(venv)],
                   check=True, timeout=90)
    subprocess.run(["uv", "pip", "install", "--python", str(executable), "--require-hashes",
                    "--only-binary=:all:", "-r", str(requirements)], check=True, timeout=120)
    results, reasons = work / "results.csv", work / "reasons.json"
    env = dict(HOME=str(work), PATH="/usr/bin:/bin", LANG="C.UTF-8", TMPDIR=str(work),
               PYTHONPATH=os.pathsep.join(map(str, (django, ROOT / "scripts", compat))),
               LD_LIBRARY_PATH=str(library), BRIAR_RUNTIME_CSV=str(results), BRIAR_REASONS=str(reasons))
    probe = json.loads(subprocess.check_output([executable, "-B", "-c", _PROBE], env=env,
                                               cwd=django / "tests", timeout=60))
    (work / "probe.json").write_text(json.dumps(probe, sort_keys=True, indent=2) + "\n")
    if (probe["source_id"] != SOURCE_ID or probe["sqlite"] != "3.34.1" or not probe["library_loaded"]
            or probe["django"] != "5.2.20" or probe["json_error"] != "no such function: json"
            or "syntax error" not in probe["returning_error"]
            or probe["features"] != {"supports_json_field": False, "has_json_object_function": False,
                                     "can_return_columns_from_insert": False, "supports_expression_defaults": True}):
        raise RuntimeError("Unexpected SQLite runtime or Django capabilities, see probe.json")
    with (work / "replay.log").open("xb") as log:
        subprocess.run([executable, "-B", "runtests.py", "--parallel=1", "--verbosity=2",
                        "--settings=replay_settings", *CASES], cwd=django / "tests", env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
    with results.open(encoding="utf-8", newline="") as stream:
        actual = [(r["runtime_name"], r["defining_method"], r["python"]) for r in csv.DictReader(stream)]
    if sorted(actual) != sorted((label, label, "passed") for label in CASES) or json.loads(reasons.read_bytes()) != []:
        raise RuntimeError(f"Unexpected Django results: {actual}")
    print(f"Passed all {len(CASES)} original cases using SQLite 3.34.1. Results in {work}")
    return library


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--archive", type=Path, help="Local copy of the Django sdist from uv.lock")
    parser.add_argument("--sqlite-archive", type=Path, help="Local sqlite-amalgamation-3340100.zip")
    parser.add_argument("--python", type=Path, default=Path("/usr/bin/python3"))
    args = parser.parse_args()
    run(args.archive, args.work, args.sqlite_archive, args.python)
