"""Build a Linux handoff from the files checked by scripts/verify.sh."""

import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist"
PATTERNS = (
    "README.md", "PROPOSAL.md", ".gitignore", ".gitattributes", ".github/workflows/verify.yml",
    "framework/*.blood", "framework/package.lock", "framework/blood-lint.json",
    "framework/native/libsodium.so", "framework/starter/*.in", "framework/polls",
    "postgres/*.blood", "postgres/package.lock", "postgres/test_pg.py",
    "scripts/*.py", "scripts/*.sh", "scripts/consumer_tests.blood", "docs/*.md", "docs/benchmark.json",
    "notices/blood/LICENSE", "notices/blood/THIRD-PARTY-NOTICES.md", "notices/blood/UNICODE-LICENSE.txt",
    "compatibility/.gitignore", "compatibility/README.md", "compatibility/LICENSE.Django",
    "compatibility/*.py", "compatibility/pyproject.toml", "compatibility/uv.lock",
    "compatibility/fixtures/querydict.json", "compatibility/polls/**/*.py",
    "compatibility/polls/templates/polls/*.html", "compatibility/reports/comparison.json",
    "deploy/nginx.conf.in", "deploy/briar.service",
    "compatibility/reports/django-tests.csv", "compatibility/reports/django-ports.json",
    "compatibility/reports/django-runtime.csv", "compatibility/reports/runtime-areas.csv",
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
    return sorted(files)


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
    if (load["binary_sha256"] != digest or load["restart_and_integrity"] != "passed"
            or not load["counts"]["writes"] or load["total"] != sum(load["counts"].values())):
        raise SystemExit("Missing or stale mixed-workload test results for this executable")
    if set(load["latency_by_operation"]) != set(load["counts"]):
        raise SystemExit("Missing per-operation latency results")
    recovery = json.loads((ROOT / "compatibility/reports/recovery.json").read_text())
    trials = recovery["trials"]
    if (recovery.get("binary_sha256") != digest or recovery.get("restart_readiness_and_integrity") != "passed"
            or [t["delay_ms"] for t in trials] != [0, 2, 10, 25, 50]):
        raise SystemExit("Missing or stale interrupted-write test results")
    for trial in trials:
        acknowledged = trial["acknowledged"]
        if not (2 <= acknowledged <= trial["persisted"] <= 6 and acknowledged + trial["interrupted"] == 6):
            raise SystemExit("Inconsistent interrupted-write results")
    return digest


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
    from port_report import audit, table

    areas = audit()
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
    source = (ROOT / "framework/package.blood").read_text()
    version = re.search(r'version: "([0-9]+\.[0-9]+\.[0-9]+)"', source)[1]
    prefix = f"briar-{version}"
    files = inputs()
    check_reports(check_binary())
    subprocess.run([sys.executable, ROOT / "scripts/runtime_report.py", "--check"], check=True)
    OUT.mkdir(exist_ok=True)
    name = f"{prefix}-linux-x86_64.tar.gz"
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        path = Path(work) / name
        with path.open("wb") as file, gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode="w") as archive:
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
