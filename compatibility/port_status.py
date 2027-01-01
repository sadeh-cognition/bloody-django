"""Cross-check named Blood ports with the source inventory and native workspace verdicts."""

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HOME = Path(__file__).resolve().parent
FRAMEWORK = HOME.parent / "framework"
FILES = HOME / "reports"
LABEL = re.compile(r'^test "(django|related|pending) ([\w.]+)"\s*\{', re.MULTILINE)
MARKER = re.compile(r'^// (pending|pending-related) "([\w.]+)"[ \t]*$', re.MULTILINE)
_RESERVED = re.compile(
    r'^[ \t]*(?:test\s*"(?:django|related|pending(?:-related)?)(?:\s|"|$)|//[ \t]*pending(?:-related)?[ \t]*")',
    re.MULTILINE,
)
# These sets are deliberately independent. Pending entries are source
# locations only. A passing SQLite original is still replayed in Python.
NATIVE_KINDS = {"django", "related"}
REFERENCE_KINDS = {"django", "pending"}
PENDING_KINDS = {"pending", "pending-related"}
PENDING_NOTE = "Pending behavioral review, no native test"
_SEP = r'(?:\s|;|//[^\n]*(?:\n|$))*'
_OBVIOUS_PLACEHOLDER = re.compile(
    _SEP + r'(?:'
    r'assert\s+true'
    r'|let\s+(?P<flag>\w+)\s*=\s*true' + _SEP + r'assert\s+(?P=flag)'
    r'|let\s+(?P<off>\w+)\s*=\s*false' + _SEP + r'assert\s+!\s*(?P=off)'
    r'|assert\s+HttpResponse\.new\(\s*"(?:[^"\\]|\\.)*"\s*,\s*(?P<code>\d+)\s*\)'
    r'\?\.status_code\(\)\s*==\s*(?P=code)'
    r'|admin_validate_script_settings\(\s*AdminScriptEnv\s*\{\s*has_settings\s*:\s*true\s*,'
    r'\s*valid_module\s*:\s*true\s*,?\s*\}\s*\)\?'
    r'|let\s+(?P<var>\w+)(?:\s*:\s*\w+)?\s*=\s*(?P<value>"(?:[^"\\\n]|\\.)*"|-?\d+|true|false)'
    + _SEP + r'assert\s+(?P=var)\s*==\s*(?P=value)'
    r'|assert\s+(?P<literal>"[^"\n]*"|\d+)\s*==\s*(?P=literal)'
    r')?' + _SEP + r'\}'
)


def check_body(source, match, path, line):
    """Reject known empty checks. A clean scan still requires human review."""
    if match[1] in PENDING_KINDS:
        raise ValueError(f'{path}:{line} pending labels cannot execute. Use // pending "{match[2]}"')
    if _OBVIOUS_PLACEHOLDER.match(source, match.end()):
        raise ValueError(f"{path}:{line} placeholder for {match[2]}. "
                         "Exercise the upstream behavior or use a pending marker.")


def records(path, source, *, migrating=False):
    """Yield canonical declarations and non-executable review markers."""
    for start in _RESERVED.finditer(source):
        line = source.count("\n", 0, start.start()) + 1
        marker = MARKER.match(source, start.start())
        match = marker or LABEL.match(source, start.start())
        if not match or not path.name.endswith("_tests.blood"):
            raise ValueError(f"{path}:{line} malformed or misplaced upstream label")
        if not marker and (not migrating or match[1] == "django"):
            check_body(source, match, path, line)
        yield match, line


def index_sources(sources, definitions, *, migrating=False):
    entries = {}
    for path, source in sources.items():
        for match, line in records(path, source, migrating=migrating):
            kind, name = match.groups()
            if name in entries:
                raise ValueError(f"Duplicate upstream label {name}")
            entries[name] = (kind, path.name, line)
    extra = entries.keys() - definitions
    if extra:
        detail = [f"{entries[n][1]}:{entries[n][2]} {n}" for n in sorted(extra)]
        raise ValueError("No matching Django test definition for " + ", ".join(detail))
    missing = definitions - entries.keys()
    if missing:
        raise ValueError(f"Unmarked Django definitions ({len(missing)}): {sorted(missing)[:5]}")
    return entries


def check_reference_set(entries, passed):
    """An accidental label downgrade must not silently shrink the Python run."""
    selected = {name for name, (kind, _, _) in entries.items() if kind in REFERENCE_KINDS}
    if selected != passed:
        raise ValueError(f"Python rerun set differs from passing SQLite definitions: {sorted(selected ^ passed)[:5]}")


def framework_sources():
    return {path: path.read_text(encoding="utf-8") for path in sorted(FRAMEWORK.glob("*.blood"))}


def port_index(sources=None, *, migrating=False):
    with (FILES / "django-tests.csv").open(encoding="utf-8", newline="") as stream:
        definitions = [row["source_name"] for row in csv.DictReader(stream)]
    if not definitions or len(set(definitions)) != len(definitions):
        raise ValueError("Missing or duplicate Django test inventory")
    if sources is None:
        sources = framework_sources()
    entries = index_sources(sources, set(definitions), migrating=migrating)
    with (FILES / "django-runtime.csv").open(encoding="utf-8", newline="") as stream:
        passed = {row["defining_method"] for row in csv.DictReader(stream) if row["python"] == "passed"}
    check_reference_set(entries, passed)
    return entries


def native_labels(index):
    return {f"briar.{kind} {name}" for name, (kind, _, _) in index.items() if kind in NATIVE_KINDS}


def evidence_hash(framework=FRAMEWORK):
    digest = hashlib.sha256()
    linker = framework / "native/libbriar_crypto.so"
    digest.update(linker.name.encode() + b"\0" + linker.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    for path in sorted([*framework.glob("*.blood"), framework / "package.lock", framework / "native/libsodium.so"]):
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def inventory_hashes():
    hashes = {}
    for filename, rows in [("django-tests.csv",16802), ("template-audit.csv",1441)]:
        path = FILES / filename
        with path.open(encoding="utf-8", newline="") as stream:
            ids = [row["source_name"] for row in csv.DictReader(stream)]
        if len(set(ids)) != rows or len(ids) != rows:
            raise ValueError(f"Unexpected definition count or duplicate in {filename}")
        hashes[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


PRIMARY = ("release", "asan")
ALL_MODES = (*PRIMARY, "ubsan", "tsan")


def validate_report(path, index, mode):
    if mode not in ALL_MODES:
        raise ValueError(f"Unknown native mode {mode}")
    result = json.loads(path.read_text())
    if not result["ok"] or result["failed"] or result["skipped"] or result["refused"] or result["omitted"]:
        raise ValueError(f"Incomplete or failing Blood run in {path}")
    if (result.get("cached") != 0 or result.get("executed") != result["picked"]
            or result.get("exit_code") != 0 or not result["picked"]):
        raise ValueError(f"Expected a fresh execution of every selected test in {path}")
    engine = "release" if mode == "release" else "native"
    if result["requested_engine"] != engine or result["scope"].lower() != "workspace":
        raise ValueError("A full native workspace run is required")
    if mode == "release" and (not result["release"] or result["sanitizer"] != "none"):
        raise ValueError("Use a release build for the first report")
    if mode != "release" and (result["release"] or result["sanitizer"] != mode):
        raise ValueError(f"Expected {mode} instrumentation")
    executed = set()
    for choice in result["choices"]:
        name = choice["name"]
        obs = choice["observation"]
        if name in executed or choice["engine"] != engine or obs["stop"] != "Complete" or obs["ran"] < 1:
            raise ValueError(f"Unexpected test result for {name}: {obs['stop']}")
        executed.add(name)
    if len(executed) != result["passed"] or result["passed"] != result["picked"]:
        raise ValueError("Blood verdict and individual test counts disagree")
    expected = native_labels(index)
    reserved = tuple(f"briar.{kind} " for kind in NATIVE_KINDS | PENDING_KINDS)
    observed = {n for n in executed if n.startswith(reserved)}
    if expected != observed:
        raise ValueError(f"Native test coverage changed: {sorted(expected ^ observed)[:3]}")
    return executed


def validate_native(directory, index, modes=PRIMARY):
    """Compare exact names, including the framework-only regression suite."""
    if modes not in (PRIMARY, ALL_MODES):
        raise ValueError("Expected the primary or full set of native configurations")
    baseline = None
    for mode in modes:
        names = validate_report(directory / f"{mode}.json", index, mode)
        if baseline is None:
            baseline = names
        elif names != baseline:
            raise ValueError(f"{mode} and release selected different tests: {sorted(names ^ baseline)[:3]}")
    return len(baseline)


def native(destination, modes=PRIMARY):
    for mode in modes:
        flags = ["--release", "--trials", "100"] if mode == "release" else [f"--{mode}"]
        path = destination / (mode + ".json")
        print(f"Native Blood {mode}", flush=True)
        with path.open("wb") as stream:
            p = subprocess.run(["blood", "test", "--frozen", "--engine", "native", *flags, "--json"],
                               check=False, stdout=stream, cwd=FRAMEWORK,
                               env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"})
        if p.returncode:
            try:
                result = json.loads(path.read_text())
                for choice in result["choices"]:
                    obs = choice.get("observation") or {}
                    if obs.get("stop") != "Complete":
                        print(choice["name"], choice.get("refusal"), obs.get("detail"), file=sys.stderr)
                if result["refusals"]:
                    print(str(result["refusals"])[:3000], file=sys.stderr)
            except (ValueError, KeyError):
                print(path.read_text()[-2500:], file=sys.stderr)
            raise SystemExit(p.returncode)
        print(f"{mode}: {json.loads(path.read_text())['passed']} passed", flush=True)


# Source identifiers name the defining mixin. Django's runner needs a concrete
# unittest class. Execute one supported concrete backend and preserve both names.
MIXINS = {
    "serializers.tests.SerializersTestBase": "serializers.test_json.JsonSerializerTestCase",
    "serializers.tests.SerializersTransactionTestBase": "serializers.test_json.JsonSerializerTransactionTestCase",
    "staticfiles_tests.cases.TestDefaults": "staticfiles_tests.test_management.TestCollection",
    "staticfiles_tests.test_finders.TestFinders": "TestFileSystemFinder",
    "staticfiles_tests.test_management.TestNoFilesCreated": "TestCollectionDryRun",
    "mail.tests.BaseEmailBackendTests": "LocmemBackendTests",
    "template_tests.test_base.LexerTestMixin": "LexerTests",
    "messages_tests.base.BaseTests": "messages_tests.test_session.SessionTests",
    "cache.tests.BaseCacheTests": "LocMemCacheTests",
    "auth_tests.test_auth_backends.BaseModelBackendTest": "ModelBackendTest",
    "transactions.tests.DurableTestsBase": "DurableTransactionTests",
    "sessions_tests.tests.SessionTestsMixin": "DatabaseSessionTests",
    "csrf_tests.tests.CsrfViewMiddlewareTestMixin": "CsrfViewMiddlewareTests",
    "order_with_respect_to.base_tests.BaseOrderWithRespectToTests": "order_with_respect_to.tests.OrderWithRespectToBaseTests",
    "model_fields.test_generatedfield.GeneratedFieldTestMixin": "StoredGeneratedFieldTests",
    "forms_tests.tests.test_renderers.SharedTests": "DjangoTemplatesTests",
    "template_backends.test_dummy.TemplateStringsTests": "template_backends.test_django.DjangoTemplatesTests",
    "template_tests.tests.TemplateTestMixin": "DebugTemplateTests",
    "staticfiles_tests.test_storage.TestHashedFiles": "staticfiles_tests.test_storage.TestCollectionManifestStorage",
    "utils_tests.test_autoreload.IntegrationTests": "utils_tests.test_autoreload.StatReloaderTests",
}


def runnable(name):
    owner, method = name.rsplit(".", 1)
    if owner in MIXINS:
        cls = MIXINS[owner]
        if "." not in cls:
            cls = owner.rsplit(".", 1)[0] + "." + cls
        return f"{cls}.{method}"
    return name


def check_source(root, version):
    """Regenerate fixtures and rerun precisely the upstream labels in the verified sdist."""
    import sqlite3

    from inventory import write_inventory

    print(f"Reference Python {sys.version.split()[0]} with SQLite {sqlite3.sqlite_version}", flush=True)
    digest = evidence_hash()
    with tempfile.TemporaryDirectory(prefix="briar-port-audit-") as tmp:
        directory = Path(tmp)
        FILES.mkdir(exist_ok=True)
        write_inventory(root, version, FILES / "django-tests.csv")
        subprocess.run([sys.executable, HOME / "locale_data.py", "--check"], check=True)
        subprocess.run([sys.executable, HOME / "unicode_norm.py", "--check"], check=True)
        generated = directory / "template.blood"
        subprocess.run([sys.executable, HOME / "port_templates.py", "--source", root / "tests/template_tests",
                        "--output", generated, "--audit", FILES / "template-audit.csv"], check=True)
        if generated.read_text().strip() != (FRAMEWORK / "template_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated template tests differ from checked-in assertions")
        forms = subprocess.check_output([sys.executable, HOME / "port_forms.py", root], text=True)
        if forms.strip() != (FRAMEWORK / "forms_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated field tests differ from checked-in assertions")
        widgets = subprocess.check_output([sys.executable, HOME / "port_widgets.py", root], text=True)
        if widgets.strip() != (FRAMEWORK / "widgets_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated widget tests differ from checked-in assertions")
        formats = subprocess.check_output([sys.executable, HOME / "port_input_formats.py", root], text=True)
        if formats.strip() != (FRAMEWORK / "forms_input_formats_tests.blood").read_text().strip():
            raise ValueError("Regenerated input format tests differ from checked-in assertions")
        conditions = subprocess.check_output([sys.executable, HOME / "port_conditions.py", root], text=True)
        if conditions.strip() != (FRAMEWORK / "conditional_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated conditional tests differ from checked-in assertions")
        media = subprocess.check_output([sys.executable, HOME / "port_http.py", root], text=True)
        if media.strip() != (FRAMEWORK / "media_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated HTTP tests differ from checked-in assertions")
        graph = subprocess.check_output([sys.executable, HOME / "port_graph.py", root], text=True)
        if graph.strip() != (FRAMEWORK / "migration_graph_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated graph tests differ from checked-in assertions")
        optimizer = subprocess.check_output([sys.executable, HOME / "port_optimizer.py", root], text=True)
        if optimizer.strip() != (FRAMEWORK / "migration_optimizer_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated optimizer tests differ from checked-in assertions")
        autodetector = subprocess.check_output([sys.executable, HOME / "port_autodetector.py", root], text=True)
        if autodetector.strip() != (FRAMEWORK / "migration_autodetector_django_tests.blood").read_text().strip():
            raise ValueError("Regenerated migration autodetector tests differ from checked-in assertions")
        labels = sorted(n for n, (k, _, _) in port_index().items() if k in REFERENCE_KINDS)
        if len(set(map(runnable, labels))) != len(labels):
            raise ValueError("Multiple source labels resolved to the same runnable method")
        if not labels:
            raise ValueError("No Python reference labels")
        # Stay under the platform command-line length with room for environment variables.
        # On Jan 1 between 00:00 and 06:00 UTC, Django's default TIME_ZONE (America/Chicago)
        # is still in the prior year while timezone.now().year is in the new year. Run that
        # single ExtractYear(Now()) check under TIME_ZONE="UTC" while keeping all other tests
        # on Django's stock test_sqlite settings.
        import os

        utc_only = {
            "field_defaults.tests.DefaultTests.test_bulk_create_mixed_db_defaults_function",
            "field_defaults.tests.DefaultTests.test_db_default_function",
        }
        stock_labels = [n for n in labels if runnable(n) not in utc_only]
        utc_labels = [n for n in labels if runnable(n) in utc_only]
        runs = [(stock_labels[start:start + 800], None) for start in range(0, len(stock_labels), 800)]
        if utc_labels:
            runs.append((utc_labels, "sqlite_utc"))
        for chunk, custom_settings in runs:
            batch = [runnable(n) for n in chunk]
            cmd = [sys.executable, "tests/runtests.py", "--parallel", "1", "--verbosity", "2"]
            env = dict(os.environ)
            if custom_settings:
                cmd.extend(["--settings", custom_settings])
                env["PYTHONPATH"] = str(HOME) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            cmd.extend(batch)
            p = subprocess.run(cmd, check=False, cwd=root, env=env, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(p.stdout[-700:])
            if p.returncode or not re.search(rf"Ran {len(batch)} tests? in ", p.stdout) or not re.search(r"^OK$", p.stdout, re.MULTILINE):
                for line in p.stdout.splitlines():
                    if re.search(r"\.\.\. (skipped|expected failure|unexpected success|ERROR|FAIL)\b", line):
                        print(line, file=sys.stderr)
                if p.returncode:
                    print(p.stdout[-6000:], file=sys.stderr)
                raise ValueError("Django did not pass every requested label, including skip checks")
        if digest != evidence_hash():
            raise ValueError("Source changed during upstream verification")
        manifest = {"django": version, "labels": labels,
                    "inherited": {n: runnable(n) for n in labels if runnable(n) != n},
                    "source_sha256": digest, "inventory_sha256": inventory_hashes()}
        (FILES / "django-ports.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"All {len(labels)} original Django cases passed in Python")


def record(directory, modes=PRIMARY):
    index = port_index()
    source = json.loads((FILES / "django-ports.json").read_text())
    if source.get("inventory_sha256") != inventory_hashes():
        raise ValueError("Stale Django inventory. Rerun upstream.py --ports")
    if source["source_sha256"] != evidence_hash() or source["labels"] != sorted(
            n for n, (kind, _, _) in index.items() if kind in REFERENCE_KINDS):
        raise ValueError("Stale Django evidence. Rerun upstream.py --ports")
    passed = validate_native(directory, index, modes)
    with (FILES / "django-tests.csv").open() as stream:
        inventory = list(csv.DictReader(stream))
    with (FILES / "template-audit.csv").open() as stream:
        notes = {row["source_name"]: row["status"] for row in csv.DictReader(stream)}
    rows = []
    for row in inventory:
        name = row["source_name"]
        note = notes.get(name, "")
        kind, filename, line = index.get(name, ("", "", ""))
        if kind == "django":
            status = "ported"
        elif kind in PENDING_KINDS:
            status = "unreviewed"
            if note == "ported":
                raise ValueError(f"Unmatched generator claim for {name}")
            note = PENDING_NOTE
        elif kind == "related":
            status = "partial"
        elif note in ("known failing native behavior", "unresolved native behavior"):
            status = "known gap"
        else:
            status = "unreviewed"
        if note == "ported" and status != note:
            raise ValueError(f"Unmatched generator claim for {name}")
        blood = "pass" if kind in NATIVE_KINDS else ""
        rows.append((name, status, filename, line, blood, blood,
                     "pass" if kind in REFERENCE_KINDS else "", note, row["upstream"]))
    counts = dict(Counter(row[1] for row in rows))
    with (FILES / "port-status.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("source_name", "status", "native_file", "line", "release", "asan", "python", "note", "upstream"))
        writer.writerows(rows)
    summary = {"django": source["django"], "definitions": len(rows), "statuses": counts,
               **{f"{mode}_passed": passed for mode in modes}, "source_sha256": source["source_sha256"]}
    print(json.dumps(summary, indent=2))
    (FILES / "native.json").write_text(json.dumps(summary, indent=2) + "\n")
    return counts.get("ported", 0) == len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-index", action="store_true", help="Validate source labels without building or updating evidence")
    parser.add_argument("--require-complete", action="store_true", help="Reject any unresolved source definition")
    parser.add_argument("--all-sanitizers", action="store_true",
                        help="Also run UndefinedBehaviorSanitizer and ThreadSanitizer on the entire workspace")
    args = parser.parse_args()
    modes = ALL_MODES if args.all_sanitizers else PRIMARY
    index = port_index()
    if args.check_index:
        if args.all_sanitizers:
            parser.error("--all-sanitizers requires a build")
        inventory_hashes()
        counts = Counter(kind for kind, _, _ in index.values())
        print(f"{len(index)} source definitions, {len(native_labels(index))} executable labels, {dict(counts)}")
        if args.require_complete and counts["django"] != len(index):
            raise SystemExit("Incomplete Django ports")
        return
    digest = evidence_hash()
    with tempfile.TemporaryDirectory(prefix="briar-ports-") as tmp:
        native(Path(tmp), modes)
        if digest != evidence_hash():
            raise SystemExit("Source changed during native tests")
        complete = record(Path(tmp), modes)
        if args.require_complete and not complete:
            raise SystemExit("Incomplete Django ports. See reports/port-status.csv")


if __name__ == "__main__":
    main()
