"""Diagnostic replay for expected failures. Never contributes to the parity gate."""
import argparse
from contextlib import contextmanager
import csv
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib

import optional_ports as opt
import postgres_ports as pg

ROOT = opt.ROOT
SOURCE = ROOT / "expected"
COMMON = {
    "model_inheritance_regress.tests.ModelInheritanceTest.test_inheritance_values_joins",
    "queries.tests.ExcludeTest17600.test_only_orders_with_all_items_having_status_1",
    "queries.tests.NullInExcludeTest.test_col_not_in_list_containing_null",
    "sessions_tests.tests.CookieSessionTests.test_actual_expiry",
}
ARRAYS = {
    "postgres_tests.test_array.TestQuerying.test_in_including_F_object",
    "postgres_tests.test_array.TestQuerying.test_index_used_on_nested_data",
    "postgres_tests.test_array.TestQuerying.test_slice_nested",
}


def output(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


@contextmanager
def disposable(version):
    """Use the same loopback-only, throwaway PostgreSQL setup as postgres/test_pg.py."""
    if version not in pg.VERSIONS:
        raise ValueError("Unsupported PostgreSQL profile")
    password = secrets.token_hex(24)
    cid = output(
        "docker", "run", "--pull=never", "--rm", "--detach",
        "--publish", "127.0.0.1::5432", "--env", "POSTGRES_PASSWORD",
        "--tmpfs", "/var/lib/postgresql/data:rw,size=256m",
        "postgres:" + version, env={**os.environ, "POSTGRES_PASSWORD": password},
    )
    try:
        for _ in range(90):
            probe = subprocess.run(
                ["docker", "exec", cid, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                check=False, capture_output=True,
            )
            if probe.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("Disposable PostgreSQL server did not start")
        address = output("docker", "port", cid, "5432/tcp")
        if not address.startswith("127.0.0.1:"):
            raise RuntimeError("Unexpected bind address")
        actual = output("docker", "exec", cid, "psql", "-U", "postgres", "-Atc",
                        "SHOW server_version_num")
        if str(int(actual) // 10000) != version:
            raise RuntimeError("Unexpected PostgreSQL version")
        yield dict(BRIAR_REFERENCE_PORT=address.split(":")[1], BRIAR_REFERENCE_PASSWORD=password,
                   BRIAR_PG_TEST_URL=f"postgres://postgres:{password}@{address}/postgres?sslmode=disable")
    finally:
        subprocess.run(["docker", "stop", "--timeout", "3", cid], check=True, stdout=subprocess.DEVNULL)


def extract(archive, work):
    import django

    lock = tomllib.loads((opt.ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    if django.get_version() != package["version"]:
        raise ValueError("Installed Django version differs from uv.lock")
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != package["sdist"]["hash"]:
            raise ValueError("Django archive differs from uv.lock")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as source:
            source.extractall(work, filter="data")
    return work / f'django-{package["version"]}'


def reference(django_root, folder, database):
    labels = sorted(COMMON | ARRAYS if database else COMMON)
    folder.mkdir()
    outcomes = folder / "outcomes.csv"
    events = folder / "events.json"
    env = {
        **os.environ, **database,
        "BRIAR_FAILURE_BACKEND": "postgres" if database else "sqlite",
        "BRIAR_RUNTIME_CSV": str(outcomes), "BRIAR_FAILURE_EVENTS": str(events),
        "PYTHONPATH": os.pathsep.join(map(str, (SOURCE, opt.ports.HOME))),
    }
    subprocess.run([sys.executable, "-B", "tests/runtests.py", "--parallel", "1",
                    "--settings", "expected_reference", *labels], cwd=django_root, env=env, check=True)
    with outcomes.open(encoding="utf-8", newline="") as stream:
        observed = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in csv.DictReader(stream))
    if observed != [(name, name, "expected failure") for name in labels]:
        raise ValueError("A diagnostic did not run as an expected failure")
    seen = json.loads(events.read_bytes())
    if sorted((e["runtime"], e["source"]) for e in seen) != [(n, n) for n in labels]:
        raise ValueError("Missing or repeated expected-failure events")
    return seen


# The driver can report several different exceptions from an array lookup.
# These signatures are intentionally specific to the locked originals.
SIGNATURES = {
    "test_inheritance_values_joins": ("builtins.AssertionError", "2 != 1", None),
    "test_only_orders_with_all_items_having_status_1": (
        "builtins.AssertionError", "Sequences differ: <QuerySet [<Order: 1>, <Order: 2>]> != [<Order: 1>]", None,
    ),
    "test_col_not_in_list_containing_null": (
        "builtins.AssertionError", "Lists differ: ['i1', None] != ['i1']", None,
    ),
    "test_actual_expiry": (
        "builtins.AssertionError", "'foo' unexpectedly found in <django.contrib.sessions.backends.signed_cookies.SessionStore>", None,
    ),
    "test_in_including_F_object": (
        "builtins.TypeError",
        "Field 'field' expected a number but got Col(postgres_tests_nullableintegerarraymodel, "
        "postgres_tests.NullableIntegerArrayModel.id).", None,
    ),
    "test_index_used_on_nested_data": (
        "django.db.utils.ProgrammingError", "operator does not exist: integer = integer[]", "42883",
    ),
    "test_slice_nested": (
        "django.db.utils.ProgrammingError",
        "cannot subscript type integer because it does not support subscripting", "42804",
    ),
}


def validate_errors(seen):
    observations = {}
    for event in seen:
        name = event["source"]
        method = name.rsplit(".", 1)[1]
        if (method not in event["frames"] or
                (event["exception"], event["detail"], event["sqlstate"]) != SIGNATURES[method]):
            raise ValueError(f"{name} did not fail at the expected operation")
        observations[name] = {k: event[k] for k in ("exception", "detail", "sqlstate")}
    return observations


def prepare_arrays(target):
    target.mkdir()
    for path in [*pg.adapter_files(), *(SOURCE / "postgres").glob("*.blood")]:
        if path.parent == pg.PG and path.name.endswith("_tests.blood"):
            continue
        if (target / path.name).exists():
            raise ValueError(f"Duplicate PostgreSQL input {path.name}")
        shutil.copyfile(path, target / path.name)


def prepare(work, arrays):
    target = work / ("arrays" if arrays else "core")
    if arrays:
        prepare_arrays(target)
    else:
        opt.prepare("expected", target)
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=target, check=True)
    return target


def native(target, folder, database):
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1")
    if database:
        env["BRIAR_PG_TEST_URL"] = database["BRIAR_PG_TEST_URL"]
    names = sorted("briar.diagnostic " + name for name in (ARRAYS if database else COMMON))
    for mode in opt.ports.PRIMARY:
        print(f"Native {folder.name} {mode}", flush=True)
        path = folder / f"{mode}.json"
        with path.open("xb") as stream:
            subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                           cwd=target, env=env, stdout=stream, check=True)
        if sorted(opt.ports.validate_report(path, {}, mode)) != names:
            raise ValueError("Incomplete diagnostic manifest")
    return names


def digest():
    result = hashlib.sha256(opt.ports.evidence_hash().encode())
    result.update(pg.source_hash().encode())
    for path in [*sorted(SOURCE.rglob("*.blood")), SOURCE / "expected_reference.py",
                 Path(__file__).resolve(), Path(opt.__file__).resolve()]:
        result.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        result.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return result.hexdigest()


def run(work, archive, reports):
    before = digest()
    reports.mkdir(parents=True, exist_ok=False)
    if not archive:
        import urllib.request
        lock = tomllib.loads((opt.ports.HOME / "uv.lock").read_text(encoding="utf-8"))
        sdist = next(p for p in lock["package"] if p["name"] == "django")["sdist"]
        archive = work / "django.tar.gz"
        with urllib.request.urlopen(sdist["url"], timeout=45) as response:
            archive.write_bytes(response.read(sdist["size"] + 1))
    django_root = extract(archive, work)
    observations = {}
    core = prepare(work, False)
    sqlite = reports / "sqlite"
    errors = validate_errors(reference(django_root, sqlite, {}))
    native_tests = native(core, sqlite, {})
    observations["sqlite"] = dict(expected_failures=errors, native_tests=native_tests)
    pgwork = prepare(work, True)
    for version in pg.VERSIONS:
        profile = "postgres" + version
        directory = reports / profile
        with disposable(version) as db:
            errors = validate_errors(reference(django_root, directory, db))
            native_tests = native(pgwork, directory, db)
        observations[profile] = dict(expected_failures=errors, native_tests=native_tests)
    if digest() != before:
        raise ValueError("Diagnostic sources changed during replay")
    result = dict(source_sha256=before, django="5.2.20", parity_credit=0, modes=list(opt.ports.PRIMARY),
                  observations=observations)
    (reports / "expected-failures.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("Seven expected failures verified separately. Zero parity credit.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-expected-") as directory:
        run(Path(directory), args.archive, args.reports.resolve())


if __name__ == "__main__":
    main()
