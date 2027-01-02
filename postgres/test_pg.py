"""Run the optional PostgreSQL adapter against a disposable loopback database."""
import argparse
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "compatibility"))

import postgres_ports



def output(*args: str, **kwargs) -> str:
    return subprocess.check_output(args, text=True, **kwargs).strip()


def test_db(work: Path, image: str, upstream: bool, archive: Path | None, digest: str,
            inventory: Path | None = None) -> None:
    size = "1536m" if inventory else "256m"
    password = secrets.token_hex(24)
    cid = output(
        "docker", "run", "--pull=never", "--rm", "--detach",
        "--publish", "127.0.0.1::5432", "--env", "POSTGRES_PASSWORD",
        "--tmpfs", f"/var/lib/postgresql/data:rw,size={size}",
        image, env={**os.environ, "POSTGRES_PASSWORD": password},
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
        version = output("docker", "exec", cid, "psql", "-U", "postgres", "-Atc",
                         "SHOW server_version_num")
        major = str(int(version) // 10000)
        if major != image.split(":")[-1]:
            raise RuntimeError("Unexpected PostgreSQL server version")
        modes = []
        if upstream:
            modes.extend([["--postgres-queries"], ["--postgres-queries", "--psycopg2"]])
        if inventory:
            inventory = inventory.resolve()
            if inventory == (HERE.parent / "compatibility/reports/django-runtime.csv").resolve():
                raise ValueError("Choose a separate output file for PostgreSQL")
            modes.append(["--postgres-inventory", str(work / "runtime.csv")])
        for mode in modes:
            legacy = "--psycopg2" in mode
            driver = (["--with", "psycopg2-binary==" + postgres_ports.LEGACY_VERSION] if legacy
                      else ["--extra", "postgres"])
            cmd = ["uv", "run", "--locked", *driver, "python", "upstream.py", *mode]
            if archive:
                cmd.extend(["--archive", str(archive.resolve())])
            subprocess.run(cmd, check=True, cwd=HERE.parent / "compatibility", env={
                **os.environ,
                "UV_PROJECT_ENVIRONMENT": str(Path.home() / ".cache/briar" / ("pg-legacy" if legacy else "pg-reference")),
                "BRIAR_REFERENCE_PORT": address.split(":")[1],
                "BRIAR_PG_ORIGINALS": str(work / ("legacy.csv" if legacy else "originals.csv")),
                "BRIAR_REFERENCE_PASSWORD": password,
            })
        url = f"postgres://postgres:{password}@{address}/postgres?sslmode=disable"
        env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1", "BRIAR_PG_TEST_URL": url}
        if upstream:
            for mode, flags in (("release", ["--release", "--trials", "100"]), ("asan", ["--asan"])):
                path = work / f"{mode}.json"
                with path.open("wb") as stream:
                    result = subprocess.run(
                        ["blood", "test", "--frozen", "--engine", "native", *flags, "--json"],
                        cwd=work, env=env, stdout=stream, check=False,
                    )
                if result.returncode:
                    import json
                    report = json.loads(path.read_bytes())
                    for choice in report.get("choices", []):
                        if (choice.get("observation") or {}).get("stop") != "Complete":
                            print(choice["name"], "did not complete", file=sys.stderr)
                    raise RuntimeError(f"Native PostgreSQL {mode} run failed")
            postgres_ports.record(work, major, digest)
        else:
            subprocess.run(["blood", "test", "--frozen", "--engine", "native"], cwd=work, env=env, check=True)
        if inventory:
            # Publish only after all requested checks, on the destination filesystem.
            with tempfile.TemporaryDirectory(dir=inventory.parent) as staged:
                new = Path(staged) / "runtime.csv"
                shutil.copyfile(work / "runtime.csv", new)
                new.replace(inventory)
    finally:
        subprocess.run(["docker", "stop", "--timeout", "3", cid], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("16", "17"), default="16")
    parser.add_argument("--upstream", action="store_true", help="Also run the corresponding original Django queries")
    parser.add_argument("--runtime-inventory", type=Path, help="Record a full original Django run on PostgreSQL as CSV")
    parser.add_argument("--archive", type=Path, help="Local copy of the pinned Django sdist")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-postgres-") as tmp:
        work = Path(tmp)
        digest = postgres_ports.source_hash()
        for path in postgres_ports.adapter_files():
            target = work / path.name
            if target.exists():
                raise RuntimeError(f"PostgreSQL adapter input collision: {path.name}")
            shutil.copyfile(path, target)
        for command in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
            subprocess.run(["blood", *command], cwd=work, check=True)
        test_db(work, f"postgres:{args.version}", args.upstream, args.archive, digest, args.runtime_inventory)


if __name__ == "__main__":
    main()
