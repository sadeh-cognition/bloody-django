#!/usr/bin/env python3
"""Exercise the ORM independently of the direct-SQL test inventory.

Run python3 scripts/check_query_depth.py for the in-memory Blood SQLite adapter.
Add --postgres 16 or --postgres 17 to exercise a cached disposable Docker image
instead. Each command runs native release, ASan and a deliberate one-value
omission on a private copy. No Django inventory labels are added or retired.
"""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SUITES = ROOT / "depthchecks"
BOUNDARIES = "[1000u64,1001u64,2000u64,2050u64]"


def stage(work, postgres):
    if postgres:
        sys.path.insert(0, str(ROOT / "compatibility"))
        import postgres_ports

        sources = postgres_ports.adapter_files()
        suite = SUITES / "postgres_probes.blood"
    else:
        framework = ROOT / "framework"
        sources = [framework / "package.lock", *framework.glob("*.blood")]
        shutil.copytree(framework / "native", work / "native")
        suite = SUITES / "query_probes.blood"
    for path in [*sources, suite]:
        if path.name.endswith("_tests.blood"):
            continue
        target = work / path.name
        if target.exists():
            raise ValueError(f"Duplicate compiler input {path.name}")
        shutil.copyfile(path, target)
    source = suite.read_text()
    tests = ["briar." + name for name in re.findall(r'^test "(query depth [^"]+)"', source, re.M)]
    if len(set(tests)) != (1 if postgres else 7) or source.count(BOUNDARIES) != 1:
        raise ValueError(f"Review probe names and boundaries in {suite.name}")
    digest = hashlib.sha256()
    for path in sorted(work.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(work).as_posix().encode() + b"\0")
            digest.update(path.read_bytes() + b"\0")
    return work / suite.name, tests, digest.hexdigest()


def docker(*args, **kwargs):
    return subprocess.check_output(["docker", *args], text=True, **kwargs).strip()


@contextmanager
def temporary_postgres(major):
    # Follow postgres/test_pg.py, including its loopback and no-pull restrictions.
    password = secrets.token_hex(24)
    cid = docker("run", "--pull=never", "--rm", "--detach",
                 "--publish", "127.0.0.1::5432", "--env", "POSTGRES_PASSWORD",
                 "--tmpfs", "/var/lib/postgresql/data:rw,size=256m",
                 f"postgres:{major}", env={**os.environ, "POSTGRES_PASSWORD": password})
    try:
        for _ in range(90):
            if not subprocess.run(["docker", "exec", cid, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                                  capture_output=True).returncode:
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("Disposable PostgreSQL server did not start")
        address = docker("port", cid, "5432/tcp")
        version = docker("exec", cid, "psql", "-U", "postgres", "-Atc", "SHOW server_version_num")
        if not re.fullmatch(r"127\.0\.0\.1:\d+", address) or int(version) // 10000 != major:
            raise RuntimeError("Unexpected disposable server address or version")
        yield {"BRIAR_PG_TEST_URL": f"postgres://postgres:{password}@{address}/postgres?sslmode=disable"}
    finally:
        docker("stop", "--timeout", "3", cid)


def run(suite, tests, engine, extra, report_dir, backend, control=False):
    mode = "omission" if control else engine
    options = ["blood", "test", "--frozen", "--engine", "native", "--" + engine, suite.name, "--json"]
    env = {**os.environ, "BLOOD_JOBS": "2", "BLOOD_NO_VERDICT_CACHE": "1", **extra}
    result = subprocess.run(options, cwd=suite.parent, env=env, stdout=subprocess.PIPE)
    if report_dir:
        (report_dir / f"{backend}-{mode}.json").write_bytes(result.stdout)
    return verify(suite, tests, engine, result.stdout, result.returncode, backend, control)


def verify(suite, tests, engine, raw_report, returncode, backend, control=False):
    mode = "omission" if control else engine
    report = json.loads(raw_report)
    choices = report.get("choices", [])
    if not (
        returncode == report.get("exit_code") == int(control)
        and report.get("ok") is (not control)
        and report.get("picked") == report.get("executed") == len(tests)
        and report.get("cached") == report.get("skipped") == report.get("refused") == report.get("omitted") == 0
        and report.get("failed") == int(control)
        and report.get("passed") == len(tests) - int(control)
        and report.get("requested_engine") == ("release" if engine == "release" else "native")
        and report.get("release") is (engine == "release")
        and report.get("sanitizer") == ("asan" if engine == "asan" else "none")
        and sorted(case["name"] for case in choices) == sorted(tests)
    ):
        for case in choices:
            obs = case.get("observation") or {}
            if obs.get("stop") != "Complete":
                print(case["name"], obs.get("detail", ""), file=sys.stderr)
        raise RuntimeError(f"Unexpected {backend} {mode} native result")
    for case in choices:
        obs = case["observation"]
        target = control and case["name"] == tests[0]
        if (case["path"] != suite.name or case["cached"]
                or obs["stop"] != ("Failed" if target else "Complete")):
            raise ValueError(f"Incomplete or unexpected case {case['name']}")
        if target:
            line = next(i for i, text in enumerate(suite.read_text().splitlines(), 1)
                        if "assert query." in text and "== size.to_i64()" in text)
            if (f"{suite.name}:{line}" not in obs["detail"] or "assert failed" not in obs["detail"]
                    or "999 != 1000" not in obs["detail"]):
                raise RuntimeError(f"Control did not fail the intended count assertion. {obs['detail']}")
    print(f"{backend} {mode} verified {len(tests)} uncached observations", flush=True)
    return {"mode": mode, "sha256": hashlib.sha256(raw_report).hexdigest(),
            "suite_sha256": hashlib.sha256(suite.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", type=int, choices=(16, 17))
    parser.add_argument("--reports", type=Path, help="directory for raw native JSON and source digests")
    args = parser.parse_args()
    if hasattr(os, "nice"):
        os.nice(10)
    if args.reports:
        args.reports.mkdir(parents=True, exist_ok=True)
    backend = f"postgres{args.postgres}" if args.postgres else "sqlite"
    if args.reports and any(args.reports.glob(f"{backend}-*.json")):
        parser.error(f"Choose an output directory without previous {backend} reports")
    with tempfile.TemporaryDirectory(prefix="briar-query-depth-") as tmp:
        suite, names, digest = stage(Path(tmp), args.postgres)
        server = temporary_postgres(args.postgres) if args.postgres else nullcontext({})
        with server as env:
            records = [run(suite, names, mode, env, args.reports, backend) for mode in ("release", "asan")]
            # Omit the final requested member. A successful process or an unrelated
            # failure is an error. The original source tree is never changed.
            before = suite.read_text()
            selector = 'query.where_q(Q.one_of("num",numbers[0..size]))'
            if before.count(selector) != 1:
                raise ValueError("Membership control selector is stale")
            suite.write_text(before.replace(selector, selector.replace("..size", "..size-1")))
            records.append(run(suite, names, "release", env, args.reports, backend, control=True))
        if args.reports:
            metadata = {"backend": backend, "inputs_sha256": digest, "tests": names, "runs": records}
            (args.reports / f"{backend}-verified.json").write_text(json.dumps(metadata, indent=2) + "\n")


if __name__ == "__main__":
    main()
