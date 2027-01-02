"""Build a Linux handoff from the files checked by scripts/verify.sh."""

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist"
PATTERNS = (
    "README.md", "PROPOSAL.md", ".gitignore", ".gitattributes", ".github/workflows/verify.yml",
    "framework/*.blood", "framework/package.lock", "framework/blood-lint.json",
    "framework/native/libsodium.so", "framework/native/libbriar_crypto.so", "framework/starter/*.in", "framework/polls",
    "framework/fixtures/common-passwords.txt.gz",
    "examples/spatial/*.blood", "examples/spatial/app/*.blood", "examples/spatial/package.lock",
    "examples/spatial/*.json", "examples/spatial/reference.py",
    "gis/*.blood", "gis/fixtures/raster.tif", "gis/fixtures/raster.u8",
    "gis/fixtures/geoapp.json", "gis/fixtures/distapp.json", "gis/fixtures/geogapp.json", "gis/fixtures/relatedapp.json",
    "gis/fixtures/texas.dbf", "gis/fixtures/*/*", "gis/*.c", "gis/package.lock", "compatibility/reports/gis-ports.json",
    "gettext/*.blood", "gettext/cli/main.blood", "gettext/package.lock", "compatibility/reports/gettext-ports.json",
    "compatibility/reports/docutils-ports.json",
    "images/*.blood", "images/fixtures/**/*.*", "compatibility/reports/images-ports.json",
    "jinja/*.blood", "jinja/fixtures/**/*.html", "compatibility/reports/jinja-ports.json",
    "hashers/manifest/package.blood", "hashers/native/libbriar_passwords.so",
    "arrays/*.blood", "compatibility/reports/arrays-ports.json",
    "docviews/*.blood", "compatibility/reports/docviews-ports.json",
    "hashers/*.blood", "compatibility/reports/hashers-ports.json",
    "annotations/*.blood", "compatibility/reports/annotations-ports.json",
    "watchman/*.blood", "watchman/replay.py", "compatibility/reports/watchman-ports.json",
    "oldsqlite/*.blood", "oldsqlite/manifest/package.blood", "compatibility/reports/oldsqlite-ports.json",
    "gdal39/README.md", "gdal39/*.blood", "gdal39/*.py", "gdal39/srs.c", "gdal39/manifest/package.blood",
    "compatibility/reports/gdal39-ports.json",
    "winpaths/*.blood", "winpaths/reference/*.json", "winpaths/reference/results.csv",
    "winpaths/reference/replay.log", "compatibility/reports/winpaths-ports.json",
    "mysql80/*.blood", "mysql80/ubuntu-amd64.lock", "compatibility/reports/mysql80-ports.json",
    "maria105/*.blood", "maria105/reference/amd64.lock", "compatibility/reports/maria105-ports.json",
    "geomysql/*.blood", "compatibility/reports/geomysql-ports.json",
    "postgis/*.blood", "postgis/reference.py", "postgis/labels", "postgis/fixtures/geo3_geogapp.json",
    "compatibility/reports/postgis-ports.json",
    "thirdparty/*.blood", "thirdparty/manifest/package.*", "thirdparty/README.md", "thirdparty/reference.py", "thirdparty/requirements.lock",
    "compatibility/reports/thirdparty-ports.json",
    "examples/oracle/site.blood",
    "oracle/*.blood", "oracle/probes/*.blood", "oracle/package.lock", "oracle/labels", "oracle/*.py", "oracle/native/*.c",
    "compatibility/reports/oracle-ports.json",
    "georuntime/*.blood", "georuntime/support/trace_entry.blood", "georuntime/typed_pointer.c",
    "compatibility/reports/georuntime-ports.json",
    "compatibility/audits/oracle-union/*/*",
    "migrationwriter/*.blood", "migrationwriter/package.lock", "migrationwriter/README.md",
    "depthchecks/*.blood", "depthchecks/*.md",
    "applicability/*.blood", "applicability/observations.json",
    "runnerchecks/*.blood", "runnerchecks/reference.py",
    "controls/*.blood", "tracing/*.blood", "tracing/support/trace_entry.blood", "tracing/trace.py",
    "compatibility/reports/tracing-ports.json",
    "zoned/*.blood", "zoned/labels", "compatibility/reports/zoned-ports.json",
    "changelist/*.blood", "changelist/selenium_driver.py", "compatibility/reports/changelist-ports.json",
    "memcached/*.blood", "memcached/README.md", "memcached/replay.py", "compatibility/reports/memcached-ports.json",
    "redis/*.blood", "redis/README.md", "redis/replay.py", "compatibility/reports/redis-ports.json",
    "mariadb/*.blood", "mariadb/manifest/package.blood", "mariadb/session.c",
    "mariadb/reference/run", "mariadb/reference/labels", "mariadb/reference/passed",
    "mariadb/reference/*.py", "mariadb/reference/ubuntu-noble-amd64.lock", "compatibility/reports/mariadb-ports.json",
    "yaml/*.blood", "compatibility/reports/yaml-ports.json",
    "smtp/*.blood", "smtp/manifest/package.blood", "smtp/manifest/package.lock", "compatibility/reports/smtp-ports.json",
    "postgres/*.blood", "postgres/package.lock", "postgres/test_pg.py",
    "expected/*.blood", "expected/postgres/*.blood", "expected/*.py", "expected/expected-failures.json",
    "scripts/blood-0.0.26-rescue.patch", "scripts/blood-0.0.26-rescue.LICENSE", "docs/worker-pool-experiment.json",
    "scripts/library_site.blood", "scripts/library_tests.blood",
    "scripts/*.py", "scripts/*.sh", "scripts/consumer_tests.blood", "scripts/consumer_upload_tests.blood", "scripts/consumer_admin_site_tests.blood", "scripts/serializer_wire_probe.blood", "scripts/redis_wire_probe.blood", "scripts/popup_probe.blood", "docs/*.md", "docs/benchmark.json",
    "notices/blood/LICENSE", "notices/blood/THIRD-PARTY-NOTICES.md", "notices/blood/UNICODE-LICENSE.txt",
    "compatibility/.python-version", "compatibility/LICENSE.Unicode",
    "compatibility/.gitignore", "compatibility/README.md", "compatibility/LICENSE.Django",
    "compatibility/*.py", "compatibility/pyproject.toml", "compatibility/uv.lock",
    "compatibility/fixtures/querydict.json", "compatibility/polls/**/*.py",
    "compatibility/polls/templates/polls/*.html", "compatibility/reports/comparison.json",
    "deploy/nginx.conf.in", "deploy/briar.service",
    "compatibility/reports/django-tests.csv", "compatibility/reports/django-ports.json",
    "compatibility/reports/django-runtime.csv", "compatibility/reports/postgres-changes.csv", "compatibility/reports/runtime-areas.csv",
    "compatibility/reports/replacement-status.csv", "compatibility/reports/repeated-bodies.csv",
    "compatibility/reports/discovery.csv", "compatibility/reports/combined-outstanding.csv", "compatibility/reports/cli-ports.json", "compatibility/reports/postgres-ports-*.json",
    "compatibility/reports/outstanding.csv", "compatibility/audits/*.csv", "compatibility/audits/expanded-42e6c3b.txt",
    "compatibility/reports/port-areas.csv", "compatibility/reports/port-status.csv", "compatibility/reports/template-audit.csv",
    "compatibility/reports/native.json", "compatibility/reports/load.json", "compatibility/reports/recovery.json",
    "compatibility/reports/comparison.querydict.json", "compatibility/reports/comparison.admin.json",
    "compatibility/reports/comparison.contracts.json", "compatibility/reports/workercomparison.json",
)


def inputs():
    files = set()
    for pattern in PATTERNS:
        matches = list(ROOT.glob(pattern))
        if not matches:
            raise SystemExit(f"Missing package input {pattern}")
        for path in matches:
            if not path.is_file() or path.is_symlink() or path.resolve() != path:
                raise SystemExit(f"Expected a local regular file at {path}")
            files.add(path.relative_to(ROOT).as_posix())
    for extension in ("gis", "jinja", "images", "yaml"):
        missing = sorted(path.relative_to(ROOT).as_posix()
                         for path in (ROOT / extension / "fixtures").rglob("*")
                         if path.is_file() and path.relative_to(ROOT).as_posix() not in files)
        if missing:
            raise SystemExit(f"Unpackaged {extension} fixtures: {missing}")
    return sorted(files)


def check_workload(load, digest):
    operations = {"denied", "forms", "lists", "results", "static", "writes"}

    def interval(value, lo, hi=None):
        return (type(value) in (int, float) and math.isfinite(value) and value >= lo
                and (hi is None or value <= hi))

    def latency(row):
        values = [row.get(k) for k in ("median_ms", "p95_ms", "p99_ms")]
        return all(interval(v, 0) for v in values) and values == sorted(values)

    counts = load.get("counts", {})
    by_operation = load.get("latency_by_operation", {})
    if (load.get("binary_sha256") != digest or load.get("restart_and_integrity") != "passed"
            or type(load.get("workers")) is not int or load["workers"] != 4
            or type(load.get("clients")) is not int
            or not 1 <= load["clients"] <= 16 or type(load.get("requested_seconds")) is not int
            or not 5 <= load["requested_seconds"] <= 1800
            or not interval(load.get("seconds"), load["requested_seconds"])):
        raise SystemExit("Missing or stale mixed-workload test results for this executable")
    if (not isinstance(counts, dict) or set(counts) != operations
            or any(type(n) is not int or n <= 0 for n in counts.values())
            or type(load.get("total")) is not int or type(load.get("persisted_votes")) is not int
            or load.get("total") != sum(counts.values()) or load.get("persisted_votes") != counts["writes"]):
        raise SystemExit("Workload operation totals or persisted vote count disagree")
    if (not isinstance(by_operation, dict) or set(by_operation) != operations or not latency(load)
            or not all(isinstance(row, dict) and latency(row) for row in by_operation.values())):
        raise SystemExit("Missing or invalid latency measurements")
    resources = load.get("resources", {})
    keys = {"rss_kib", "peak_rss_kib", "threads", "open_fds"}
    if not isinstance(resources, dict) or type(resources.get("samples")) is not int or resources["samples"] < 3:
        raise SystemExit("Missing server resource samples")
    for phase in ("before", "after", "max"):
        values = resources.get(phase, {})
        if (not isinstance(values, dict) or set(values) != keys
                or any(type(v) is not int or v < 1 for v in values.values())
                or values["rss_kib"] > values["peak_rss_kib"]):
            raise SystemExit("Incomplete server resource samples")
    for key in keys:
        if max(resources["before"][key], resources["after"][key]) > resources["max"][key]:
            raise SystemExit("Inconsistent server resource maxima")


def check_binary():
    binary = ROOT / "framework/polls"
    with binary.open("rb") as file:
        header = file.read(20)
        if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00":
            raise SystemExit("Expected an x86-64 Linux executable")
        file.seek(0)
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    report = json.loads((ROOT / "docs/benchmark.json").read_text())
    if report["blood_executable_sha256"] != digest:
        raise SystemExit("Rerun the benchmark for the release executable before packaging")
    load = json.loads((ROOT / "compatibility/reports/load.json").read_text())
    check_workload(load, digest)
    recovery = json.loads((ROOT / "compatibility/reports/recovery.json").read_text())
    check_recovery(recovery, digest)
    return digest


def check_recovery(recovery, digest):
    """Check all five shutdown races, allowing requests with an unknown outcome."""
    delays = (0, 2, 10, 25, 50)
    if (not isinstance(recovery, dict) or recovery.get("binary_sha256") != digest
            or recovery.get("restart_readiness_and_integrity") != "passed"
            or not isinstance(recovery.get("trials"), list) or len(recovery["trials"]) != len(delays)):
        raise SystemExit("Missing or stale interrupted-write test results")
    for trial, delay in zip(recovery["trials"], delays):
        if (not isinstance(trial, dict) or type(trial.get("delay_ms")) not in (int, float)
                or trial["delay_ms"] != delay or any(type(trial.get(k)) is not int
                                                    for k in ("acknowledged", "interrupted", "persisted"))):
            raise SystemExit("Missing or invalid interrupted-write observation")
        acknowledged = trial["acknowledged"]
        if not (2 <= acknowledged <= trial["persisted"] <= 6 and acknowledged + trial["interrupted"] == 6):
            raise SystemExit("Inconsistent interrupted-write results")


def check_comparisons(directory, binary_sha256, source_sha256):
    def report(suffix):
        return json.loads((directory / f"{suffix}.json").read_bytes())

    for name, workers, votes in [("comparison", 0, 8), ("workercomparison", 4, 16)]:
        result = report(name)
        if (result.get("candidate") != "Blood" or result.get("django_version") != "5.2.20"
                or result.get("binary_sha256") != binary_sha256
                or result.get("workers") != workers or result.get("concurrent_votes") != votes):
            raise SystemExit(f"Wrong executable or worker profile in {name}")
        rows = result["observations"]
        if (result["failures"] or len(rows) != 65 or rows != result["reference"]
                or not all(row["ok"] is True and row["observed"] == row["expected"] for row in rows.values())
                or len(rows["concurrency.redirects"]["observed"]) != votes):
            raise SystemExit(f"Missing or unsuccessful comparison in {name}")
        if name == "comparison":
            if result.get("source_sha256") != source_sha256:
                raise SystemExit("Comparison reports refer to a different framework source")
            for suite in ("querydict", "admin", "contracts"):
                digest = hashlib.sha256((directory / f"comparison.{suite}.json").read_bytes()).hexdigest()
                if result.get("reports_sha256", {}).get(suite) != digest:
                    raise SystemExit(f"Stale {suite} comparison report. Rerun compatibility/check.py")
    groups = (
        (69, list(report("comparison.admin").values())),
        (38, [case["ok"] for case in report("comparison.querydict")]),
        (236, [case["ok"] for case in report("comparison.contracts")["cases"].values()]),
    )
    if any(len(group) != expected or not all(value is True for value in group) for expected, group in groups):
        raise SystemExit("Missing or unsuccessful tests in the comparison reports")


def check_reports(binary_sha256):
    sys.path.insert(0, str(ROOT / "scripts"))
    from port_report import audit, table, verify_document

    areas = audit()
    verify_document(areas)
    with (ROOT / "compatibility/reports/port-areas.csv").open(encoding="utf-8") as file:
        summary = list(csv.reader(file))[1:]
    if summary != [list(map(str, row)) for row in table(areas)]:
        raise SystemExit("Stale port summary. Rerun scripts/port_report.py --csv compatibility/reports/port-areas.csv")
    directory = ROOT / "compatibility/reports"
    source_sha256 = json.loads((directory / "native.json").read_bytes())["source_sha256"]
    check_comparisons(directory, binary_sha256, source_sha256)
    with (ROOT / "compatibility/reports/django-tests.csv").open(encoding="utf-8") as file:
        if sum(1 for _ in csv.DictReader(file)) != 16802:
            raise SystemExit("Unexpected source inventory for Django 5.2.20")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Validate the unpacked inputs without writing an archive")
    args = parser.parse_args()
    source = (ROOT / "framework/package.blood").read_text()
    version = re.search(r'version: "([0-9]+\.[0-9]+\.[0-9]+)"', source)[1]
    prefix = f"briar-{version}"
    files = inputs()
    fixture = ROOT / "framework/fixtures/common-passwords.txt.gz"
    expected = "3c1baed62596de36860824eb3f436d5932d37ca8b06e59df78f5a44ec175afe4"
    if hashlib.sha256(fixture.read_bytes()).hexdigest() != expected:
        raise SystemExit("Incorrect Django 5.2.20 password validation fixture")
    subprocess.run([sys.executable, ROOT / "scripts/outstanding.py"], check=True)
    check_reports(check_binary())
    subprocess.run([sys.executable, ROOT / "scripts/runtime_report.py", "--check"], check=True)
    subprocess.run([sys.executable, ROOT / "scripts/postgres_report.py"], check=True)
    for script in ("check_dispositions.py", "check_runner_evidence.py", "audit_test_depth.py"):
        subprocess.run([sys.executable, ROOT / "scripts" / script], check=True)
    if args.verify_only:
        print(f"Verified the executable and evidence for {len(files)} package inputs")
        return
    OUT.mkdir(exist_ok=True)
    name = f"{prefix}-linux-x86_64.tar.gz"
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        path = Path(work) / name
        with (
            path.open("wb") as file,
            gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as zipped,
            tarfile.open(fileobj=zipped, mode="w") as archive,
        ):
            for relative in files:
                src = ROOT / relative
                info = tarfile.TarInfo(f"{prefix}/{relative}")
                info.size = src.stat().st_size
                info.mode = 0o755 if relative == "framework/polls" or relative.endswith(".sh") else 0o644
                with src.open("rb") as stream:
                    archive.addfile(info, stream)
        with tarfile.open(path) as archive:
            if archive.getnames() != [f"{prefix}/{item}" for item in files]:
                raise SystemExit("Package inventory mismatch")
            for item in archive.getmembers():
                original = ROOT / item.name.removeprefix(prefix + "/")
                if archive.extractfile(item).read() != original.read_bytes():
                    raise SystemExit(f"Package input changed during build: {original}")
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        path.replace(OUT / name)
        (OUT / f"{name}.sha256").write_text(f"{digest}  {name}\n")
        print(f"Verified {len(files)} files in dist/{name}")
        print(f"SHA-256 {digest}")


if __name__ == "__main__":
    main()
