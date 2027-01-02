"""Verify isolated PostgreSQL ports against both live Django and native results."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import port_status as ports

ROOT = Path(__file__).resolve().parents[1]
PG = ROOT / "postgres"
VERSIONS = ("16", "17")
LEGACY_VERSION = "2.9.11"
LEGACY_CASES = frozenset({
    "backends.postgresql.tests.Tests.test_connect_pool_setting_ignored_for_psycopg2",
    "backends.postgresql.tests.Tests.test_copy_to_expert_cursors",
})
TITLE = re.compile(r'^test "postgres ([\w.]+)"\s*\{', re.MULTILINE)
RESERVED = re.compile(r'^[ \t]*test\s*"postgres(?:\s|"|$)', re.MULTILINE)


def adapter_files():
    return sorted([PG / "package.lock", *PG.glob("*.blood"), *(
        f for f in ports.FRAMEWORK.glob("db*.blood")
        if (f.name == "db.blood" or f.name.startswith("db_"))
        and not f.name.endswith("_tests.blood") and not f.name.startswith(
            ("db_sqlite_", "db_backend", "db_wrapper"))
    )])


def source_hash():
    digest = hashlib.sha256()
    for path in [*adapter_files(), PG / "test_pg.py", Path(__file__),
                 ports.HOME / "port_status.py", ports.HOME / "pg_reference.py", ports.HOME / "runtime_postgres.py",
                 ports.HOME / "runtime_sqlite.py", ports.HOME / "upstream.py", ports.HOME / "uv.lock"]:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def read_labels(sources, index, available):
    result = {}
    for path, text in sources.items():
        for start in RESERVED.finditer(text):
            match = TITLE.match(text, start.start())
            line = text.count("\n", 0, start.start()) + 1
            if not match or not path.name.endswith("_tests.blood"):
                raise ValueError(f"{path}:{line} malformed PostgreSQL test title")
            name = match[1]
            if name in result or name not in available or index.get(name, ("",))[0] not in (
                    "related", "pending-related"):
                raise ValueError(f"{path}:{line} duplicate, unknown or ineligible PostgreSQL case {name}")
            if ports._OBVIOUS_PLACEHOLDER.match(text, match.end()):
                raise ValueError(f"{path}:{line} placeholder for {name}")
            result[name] = (path.name, line)
    return result


def selection():
    sys.path.insert(0, str(ROOT / "scripts"))
    from runtime_report import postgres_baseline, read_runtime

    index = ports.port_index()
    runtime = postgres_baseline(read_runtime(ports.FILES / "django-runtime.csv"))
    passed = {row["defining_method"] for row in runtime if row["python"] == "passed"}
    legacy = {row["defining_method"] for row in runtime
              if row["python"] == "skipped" and row["runtime_name"] == row["defining_method"]
              and row["defining_method"] in LEGACY_CASES}
    if legacy != LEGACY_CASES or passed & legacy:
        raise ValueError("Check legacy driver selection against the original PostgreSQL inventory")
    labels = read_labels({p: p.read_text(encoding="utf-8") for p in PG.glob("*.blood")}, index, passed | legacy)
    if not legacy <= labels.keys():
        raise ValueError("Missing psycopg2 native tests")
    # Keep the existing 189 Django PostgreSQL checks even if no exact port exists.
    excluded = {
        "queries.test_qs_combinators.QuerySetSetOperationTests.test_unsupported_intersection_raises_db_error",
        "queries.test_qs_combinators.QuerySetSetOperationTests.test_unsupported_ordering_slicing_raises_db_error",
    }
    reference = {name for name in index if name.startswith((
        "queries.test_qs_combinators.", "aggregation.tests.AggregateTestCase.",
        "model_fields.test_decimalfield.DecimalFieldTests."
    )) and name not in excluded}
    current = {name: origin for name, origin in labels.items() if name not in legacy}
    return labels, select_originals(reference, current, runtime)


def legacy_selection(labels):
    return {name: name for name in sorted(LEGACY_CASES.intersection(labels))}


def select_originals(reference, labels, runtime):
    """Replay every passing concrete realization of a backend-only method."""
    selected = {ports.runnable(name): name for name in reference}
    if not reference or len(selected) != len(reference):
        raise ValueError("Missing or duplicate Django PostgreSQL reference labels")
    seen = set()
    for row in runtime:
        name = row["defining_method"]
        if name not in labels or row["python"] != "passed":
            continue
        invocation = row["runtime_name"]
        if not invocation or invocation in seen or selected.get(invocation, name) != name:
            raise ValueError(f"Ambiguous Django PostgreSQL runtime label: {invocation}")
        seen.add(invocation)
        selected[invocation] = name
    if {selected[key] for key in seen} != set(labels):
        raise ValueError("Missing passing Django PostgreSQL runtime label")
    return selected


def check_originals(path, selected):
    with path.open(encoding="utf-8", newline="") as stream:
        actual = Counter((r["runtime_name"], r["defining_method"], r["python"]) for r in csv.DictReader(stream))
    expected = Counter((runtime, method, "passed") for runtime, method in selected.items())
    if not expected or actual != expected:
        raise ValueError(f"Django PostgreSQL method or outcome mismatch: {list((actual-expected) or (expected-actual))[:3]}")


def native_manifest():
    """Account for standalone adapter regressions as well as named ports."""
    names = set()
    for path in PG.glob("*.blood"):
        for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not re.match(r"^\s*test\b", text):
                continue
            match = re.match(r'^test "([^"\\]+)"\s*\{', text)
            if not match or not path.name.endswith("_tests.blood"):
                raise ValueError(f"{path}:{line} expected a literal test title")
            name = "briar." + match[1]
            if name in names:
                raise ValueError(f"{path}:{line} duplicate test title {name}")
            names.add(name)
    if not names:
        raise ValueError("Empty PostgreSQL suite")
    return names


def check_blood(directory, labels):
    names = {f"briar.postgres {method}" for method in labels}
    manifest = native_manifest()
    baseline = None
    for mode in ports.PRIMARY:
        executed = ports.validate_report(directory / f"{mode}.json", {}, mode)
        if executed != manifest:
            raise ValueError(f"Native PostgreSQL suite differs: {sorted(executed ^ manifest)[:3]}")
        observed = {n for n in executed if n.startswith("briar.postgres ")}
        if observed != names:
            raise ValueError(f"Native PostgreSQL labels differ: {sorted(observed ^ names)[:3]}")
        if baseline is not None and executed != baseline:
            raise ValueError("PostgreSQL release and ASan tests differ")
        baseline = executed
    return sorted(baseline)


def summary(version, digest, labels, selected, executed):
    if version not in VERSIONS:
        raise ValueError("Unexpected PostgreSQL version")
    return {
        "django": "5.2.20", "postgres": version, "source_sha256": digest,
        "psycopg2_binary": LEGACY_VERSION, "psycopg2_methods": legacy_selection(labels),
        "python_passed": len(selected) + len(legacy_selection(labels)), "release_passed": len(executed), "asan_passed": len(executed),
        "native_tests": executed, "methods": sorted(labels),
        "python_methods": dict(sorted(selected.items())),
    }


def report_path(version):
    return ports.FILES / f"postgres-ports-{version}.json"


def record(directory, version, digest):
    labels, selected = selection()
    check_originals(directory / "originals.csv", selected)
    check_originals(directory / "legacy.csv", legacy_selection(labels))
    executed = check_blood(directory, labels)
    if source_hash() != digest:
        raise ValueError("PostgreSQL sources changed during verification")
    result = summary(version, digest, labels, selected, executed)
    dest = report_path(version)
    temporary = dest.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    temporary.replace(dest)
    print(f"PostgreSQL {version} passed {len(selected)} psycopg 3 and {len(legacy_selection(labels))} psycopg2 Django executions, {len(executed)} native "
          f"tests in each mode and {len(labels)} matched adaptations")


def audit():
    labels, selected = selection()
    digest = source_hash()
    manifest = sorted(native_manifest())
    previous = None
    for version in VERSIONS:
        data = json.loads(report_path(version).read_bytes())
        executed = data["native_tests"]
        if executed != manifest or data != summary(
                version, digest, labels, selected, executed):
            raise ValueError(f"Incomplete or stale PostgreSQL {version} verification")
        if {n for n in executed if n.startswith("briar.postgres ")} != {f"briar.postgres {n}" for n in labels}:
            raise ValueError("PostgreSQL method does not have a matching native test")
        if previous is not None and previous != executed:
            raise ValueError("PostgreSQL versions ran different tests")
        previous = executed
    return labels
