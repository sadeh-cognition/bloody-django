"""Run the optional PostgreSQL adapter against a disposable loopback database."""
import argparse
import os
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def output(*args: str, **kwargs) -> str:
    return subprocess.check_output(args, text=True, **kwargs).strip()


def test_db(work: Path, image: str, upstream: bool, archive: Path | None, inventory: Path | None = None) -> None:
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
        modes = []
        if upstream:
            modes.append(["--postgres-queries"])
        if inventory:
            modes.append(["--postgres-inventory", str(inventory.resolve())])
        for mode in modes:
            cmd = ["uv", "run", "--locked", "--extra", "postgres", "python",
                   "upstream.py", *mode]
            if archive:
                cmd.extend(["--archive", str(archive.resolve())])
            subprocess.run(cmd, check=True, cwd=HERE.parent / "compatibility", env={
                **os.environ,
                "UV_PROJECT_ENVIRONMENT": str(Path.home() / ".cache/briar/pg-reference"),
                "BRIAR_REFERENCE_PORT": address.split(":")[1],
                "BRIAR_REFERENCE_PASSWORD": password,
            })
        url = f"postgres://postgres:{password}@{address}/postgres?sslmode=disable"
        subprocess.run(["blood", "test", "--frozen", "postgres_tests.blood"], cwd=work,
                       env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1", "BRIAR_PG_TEST_URL": url}, check=True)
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
        for file in ("package.blood", "package.lock", "postgres.blood", "postgres_tests.blood"):
            shutil.copyfile(HERE / file, work / file)
        for path in (HERE.parent / "framework").glob("db*.blood"):
            # The standalone adapter shares the ORM, not the SQLite runtime,
            # form adapters, or per-connection debugging layer. Those depend
            # on the full framework and run in the native workspace suite.
            if path.name.endswith("_tests.blood") or path.name.startswith(
                ("db_sqlite_", "db_backend", "db_wrapper")
            ):
                continue
            shutil.copyfile(path, work / path.name)
        for command in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
            subprocess.run(["blood", *command], cwd=work, check=True)
        test_db(work, f"postgres:{args.version}", args.upstream, args.archive, args.runtime_inventory)


if __name__ == "__main__":
    main()
