"""Pair Oracle Django references with live, independent native OCI sessions."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import mariadb_ports
import platform_ports as platform

ports = platform.ports
opt = platform.opt
ROOT = platform.ROOT
OVERLAY = ROOT / "oracle"
sys.path.insert(0, str(ROOT))
from oracle import build, client, fixture, service

REFERENCE_SERVERS = {"ordinary": "xe", "legacy": "xe", "spatial": "free"}
LABELS_SHA256 = "bd50331328f8bc41b724d07bb69193eabd3c939a02f0182d3c18c8769e544cdc"


def labels():
    data = (OVERLAY / "labels").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != LABELS_SHA256:
        raise ValueError("Unexpected Oracle selection")
    return data.decode().splitlines()


def profiles():
    groups = {"ordinary": [], "legacy": [], "spatial": []}
    for method in labels():
        if method.startswith("gis_tests."):
            key = "spatial"
        elif method.endswith((".test_cx_Oracle_not_support_pooling", ".test_hidden_no_data_found_exception")):
            key = "legacy"
        else:
            key = "ordinary"
        groups[key].append(method)
    return groups


def inputs():
    return [*OVERLAY.glob("*.blood"), OVERLAY / "package.lock", ROOT / "framework/db_hashes.blood"]


def spatial_inputs():
    return [path for path in inputs() if not path.name.endswith("_tests.blood") or
            path.name in ("session_tests.blood", "spatial_tests.blood")]


def plan():
    index = ports.port_index()
    selection = set(labels())
    titles, entries = set(), {}
    spatial_titles = set()
    selected = set(spatial_inputs())
    for path in inputs():
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            match = opt.TITLE.match(line)
            if not match or not path.name.endswith("_tests.blood") or match[1] in titles:
                raise ValueError(f"{path}:{i} invalid or duplicate title")
            titles.add(match[1])
            if path in selected:
                spatial_titles.add(match[1])
            tag, _, label = match[1].partition(" ")
            if tag != "oracle":
                if tag != "Oracle":
                    raise ValueError(f"{path}:{i} invalid suite")
                continue
            if (label not in selection or label in entries or
                    index.get(label, ("",))[0] != "pending-related"):
                raise ValueError(f"{path}:{i} invalid Oracle case {label}")
            entries[label] = (path.name, i)
    if set(entries) != selection:
        raise ValueError(f"Incomplete Oracle ports: {selection - entries.keys()}")
    groups = profiles()
    if set(groups) != set(REFERENCE_SERVERS) or set(groups["spatial"]) != {
            name.partition(" ")[2] for name in spatial_titles if name.startswith("oracle ")}:
        raise ValueError("Spatial workspace differs from the original GeoDjango selection")
    spatial = dict(image=service.FREE_IMAGE, oracle=service.PROFILES["free"][2], max_string_size="STANDARD",
                   native_tests=sorted("briar." + name for name in spatial_titles),
                   release_passed=len(spatial_titles), asan_passed=len(spatial_titles),
                   python_passed=len(groups["spatial"]))
    digest = hashlib.sha256()
    digest.update(ports.evidence_hash().encode())
    dependencies = [
        *inputs(), *OVERLAY.glob("*.py"), OVERLAY / "labels", *OVERLAY.glob("native/*.c"),
        Path(__file__).resolve(), Path(platform.__file__).resolve(), Path(opt.__file__).resolve(),
        Path(mariadb_ports.__file__).resolve(), ports.HOME / "port_status.py", ports.HOME / "uv.lock",
        ports.HOME / "pyproject.toml", ports.FILES / "django-runtime.csv", ports.FILES / "django-tests.csv",
    ]
    for path in sorted(dependencies):
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Expected regular file {path}")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return entries, dict(source_sha256=digest.hexdigest(), methods=sorted(entries),
                         native_tests=sorted("briar." + name for name in titles),
                         release_passed=len(titles), asan_passed=len(titles), python_passed=len(entries),
                         image=service.IMAGE, oracle="21.3.0.0.0", max_string_size="EXTENDED",
                         reference_servers=REFERENCE_SERVERS, spatial=spatial, oci_client_image=service.IMAGE,
                         threaded_pool="ASan and UBSan", profiles=groups, django="5.2.20", oracledb="26.2.0", cx_Oracle="8.3.0")


def audit():
    return platform.audit("oracle", plan)


def validate_reference(rows, cases):
    actual = sorted((r["runtime_name"], r["defining_method"], r["python"]) for r in rows)
    if actual != sorted((label, label, "passed") for label in cases):
        raise ValueError("Expected one passing Django original per Oracle case")


def originals(source, reports, container, env, profile):
    for group, cases in profiles().items():
        if REFERENCE_SERVERS[group] != profile:
            continue
        credentials = service.create_user(container, "BRIARREF" + group.upper(), profile=profile)
        if group == "ordinary":
            service.schema_creator(container, credentials["BRIAR_ORACLE_USER"])
        command = [sys.executable]
        if group in ("legacy", "spatial"):
            credentials["BRIAR_ORACLE_LEGACY"] = "1"
            command = ["uv", "run", "--no-project", "--python", "3.10",
                       "--with", "Django==5.2.20", "--with", "cx_Oracle==8.3.0",
                       "--with", "Pillow==12.2.0", "python"]
        path = reports / (group + ".csv")
        path.write_text("runtime_name,defining_method,python\n", encoding="utf-8")
        with (reports / (group + ".log")).open("xb") as log:
            subprocess.run([*command, "-I", "-B", OVERLAY / "reference.py", source, *cases],
                           env={**env, **credentials, "BRIAR_RUNTIME_CSV": str(path)}, cwd=source / "tests",
                           check=True, stdout=log, stderr=subprocess.STDOUT, timeout=600)
        with path.open(newline="", encoding="utf-8") as stream:
            validate_reference(csv.DictReader(stream), cases)


def stress_pool(work, container, runtime, env):
    # Exercise concurrent checkouts, stale handle rejection and outstanding
    # sessions after pool close separately from the named Django cases.
    tool = work / "check_threads"
    include = Path(runtime["ORACLE_HOME"]) / "rdbms/public"
    subprocess.run([os.environ.get("BLOOD_CC", "clang"), "-std=gnu11", "-O1", "-g",
                    "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                    "-fno-omit-frame-pointer", "-isystem", include, OVERLAY / "native/check_threads.c",
                    "-ldl", "-pthread", "-o", tool], check=True)
    stress = {**env, **service.create_user(container, "BRIARSTRESS")}
    subprocess.run([tool], env=stress, check=True, timeout=120)


def run_profile(source, work, reports, expected, profile):
    work.mkdir()
    spatial = profile == "free"
    contract = expected["spatial"] if spatial else expected
    output = reports / "free" if spatial else reports
    if spatial:
        output.mkdir()
    native = work / "blood"
    native.mkdir()
    for path in spatial_inputs() if spatial else inputs():
        shutil.copyfile(path, native / path.name)
    with service.database(profile=profile) as (container, dsn, version):
        if version != contract["oracle"]:
            raise RuntimeError(f"Unexpected {profile} version {version}")
        if spatial:
            observed = service.admin(container, "select value from v$parameter where name='max_string_size';",
                                     profile=profile)
            if observed != contract["max_string_size"]:
                raise RuntimeError(f"Unexpected Free string configuration {observed}")
        else:
            service.enable_extended(container)
        runtime = client.client_env(container, work)
        env = dict(os.environ, **runtime, BLOOD_NO_VERDICT_CACHE="1", BRIAR_ORACLE_DSN=dsn,
                   BRIAR_ORACLE_PROFILE=profile)
        env.pop("BRIAR_ORACLE_LEGACY", None)
        if os.environ.get("LD_LIBRARY_PATH"):
            env["LD_LIBRARY_PATH"] += ":" + os.environ["LD_LIBRARY_PATH"]
        if spatial:
            # Require the round trip in the same instance which runs GeoDjango.
            preflight = {**env, **service.create_user(container, "BRIARPREFLIGHT", profile=profile)}
            fixture.populate(source, preflight, check_roundtrip=True)
        originals(source, reports, container, env, profile)
        if not spatial:
            stress_pool(work, container, runtime, env)
        for mode in ports.PRIMARY:
            test_env = {**env, **service.create_user(container, "BRIAR" + mode.upper(), profile=profile)}
            test_env["BLOOD_JOBS"] = "1"
            fixture.populate(source, test_env)
            build.build(native, Path(runtime["ORACLE_HOME"]), asan=mode == "asan")
            for action in ("check", "lint"):
                subprocess.run(["blood", action, "--frozen"], cwd=native, env=test_env, check=True)
            with (output / (mode + ".json")).open("xb") as stream:
                subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                               env=test_env, cwd=native, stdout=stream, timeout=600, check=True)
    opt.verify_native(output, contract["native_tests"])
    print(f"{profile} {version}: {len(contract['native_tests'])} native tests per mode", flush=True)


def run(archive, work, reports):
    _, expected = plan()
    source = mariadb_ports.django_source(archive, work)
    reports.mkdir(parents=True, exist_ok=False)
    for profile in ("free", "xe"):
        run_profile(source, work / profile, reports, expected, profile)
    for group, cases in expected["profiles"].items():
        with (reports / (group + ".csv")).open(newline="", encoding="utf-8") as file:
            validate_reference(csv.DictReader(file), cases)
    opt.verify_native(reports / "free", expected["spatial"]["native_tests"])
    platform.finish(plan, "oracle", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-oracle-") as tmp:
        work = Path(tmp)
        run(args.archive, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
