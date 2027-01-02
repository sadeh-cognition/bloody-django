"""Run migration depth checks separately from the Django port inventory.

Run python3 -B scripts/check_migration_depth.py --reports /tmp/briar-migration-depth
with a new report directory. These tests confer zero Django parity credit.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import port_status as ports

FRAMEWORK = ROOT / "framework"
SOURCE = ROOT / "depthchecks/migration_probes.blood"
UNIT = "migration_probes_tests.blood"
SCREEN = ROOT / "compatibility/audits/test-depth-review.csv"
PREFIX = "migration depth "
# Short names identify distinct screened rows. Mapping to a probe records which
# behavior it exercises, never a successful Django comparison.
CASES = {
    "managed state transitions": (
        "managed_to_unmanaged unmanaged_delete unmanaged_to_managed",
        "Generated AlterModelOptions and DeleteModel operations, including managed metadata."),
    "unmanaged target keys": (
        "unmanaged_custom_pk",
        "Inspect foreign-key target in generated cross-app CreateModel with ordinary and custom keys."),
    "proxy lifecycle": (
        "proxy create_proxy_model delete_proxy_model",
        "Detection and state changes without physical proxy tables. Proxy-to-concrete transition is outside this probe."),
    "composite key replacement": (
        "remove_composite_pk",
        "Check ordered RemoveField then AlterField and preservation of the id default. No composite-key DDL."),
    "foreign target rename": (
        "rename_field_foreign_key_to_field",
        "Generated rename updates ForeignKey.to_fields and does not add a redundant alteration."),
    "reordered foreign key model": (
        "rename_model_with_fks_in_different_position",
        "Recognize an unchanged model with reordered FK and text fields under a new name."),
    "model rename and emitted module": (
        "makemigrations_model_rename_interactive",
        "Publish initial and detected rename modules and apply logical history. Interactive prompting only handles field renames."),
    "explicit intermediary rename": (
        "rename_m2m_through_model",
        "Detect a through-model rename and resolve the new intermediary from applied historical state."),
    "cross app reverse reference": (
        "rename_model rename_model_reverse_relation_dependencies",
        "Check the rename and rewritten inbound FK. No assertion about a previous migration graph leaf."),
    "preserved relation column": (
        "rename_related_field_preserved_db_column",
        "Execute an explicit rename without moving the physical FK. Automatic AlterField plus RenameField inference is unverified."),
    "model options merge": (
        "alter_model_options alter_model_options_emptying",
        "Apply and clear metadata without dropping table metadata. Public deconstruction lacks AlterModelOptions."),
    "remove scalar and restore default": (
        "remove_field",
        "Inspect operation metadata, run forward and reverse, verify preserved rows and restored default."),
    "remove foreign key": (
        "remove_fk",
        "Remove the physical FK and restore its referential integrity on reversal."),
    "remove independent check constraints": (
        "remove_constraint",
        "Drop two CHECK rules in sequence and verify rejection and acceptance before and after each change."),
    "SQLite deferred and covering constraints": (
        "remove_covering_unique_constraint remove_deferred_unique_constraint",
        "SQLite state-only removal with empty SQL. Other database backends need distinct checks."),
    "remove partial uniqueness": (
        "remove_partial_unique_constraint",
        "Enforce a conditional unique index, allow duplicates after removal, and re-enforce on reversal."),
    "unique together preserves single keys": (
        "remove_unique_together_on_pk_field remove_unique_together_on_unique_field",
        "Exercise single-field uniqueness after removing the redundant unique-together index."),
    "generated columns remove and restore": (
        "remove_generated_field_stored remove_generated_field_virtual",
        "Project RemoveField and reverse AddField for real DROP COLUMN. Direct computed_operation RemoveField is unsupported."),
    "automatic intermediary removal": (
        "remove_field_m2m",
        "Project RemoveField and reverse AddField for physical teardown. join_operation lacks direct RemoveField."),
    "explicit intermediary ownership": (
        "remove_field_m2m_with_through",
        "Project relation removal and explicitly delete then recreate its through model."),
    "many to many repoint": (
        "repoint_field_m2m",
        "Resolve new automatic through target in state. Physical table repointing and saved relations are unverified."),
    "duplicate references survive model rename": (
        "rename_m2m_field_with_2_references",
        "Rename two distinct recursive relations and check their links survive in both directions."),
    "named expression metadata removal": (
        "remove_func_index remove_func_unique_constraint",
        "Detect and apply named expression metadata removals. The SQL planner rejects expression index and constraint DDL."),
    "renamed m2m target canonical case": (
        "renamed_referenced_m2m_model_case",
        "Resolve the canonical referenced target after applying a model rename."),
}
UNSUPPORTED = {
    "args_kwargs_signature": "A custom signature must bind positional arguments to names and deduplicate import paths.",
    "args_signature": "No reflection over a custom operation constructor or module import.",
    "empty_signature": "Custom zero-argument operations need a qualified module and multiline formatting.",
    "expand_args_signature": "No expand_args list handling or custom module import.",
    "keyword_only_args_signature": "No positional and keyword-only constructor introspection.",
    "kwargs_signature": "No custom constructor defaults or qualified import resolution.",
    "multiline_args_signature": "No custom constructor string escaping and named multiline argument handling.",
    "nested_args_signature": "Nested custom operations and their import sets are not represented.",
    "nested_operation_expand_args_signature": "No recursive list expansion for custom operations and imports.",
    "custom_operation": "The typed MigrationProgram renderer cannot import arbitrary custom operation classes.",
}


def coverage():
    source = SOURCE.read_text(encoding="utf-8")
    names = re.findall(r'^test "([^"]+)" ', source, re.MULTILINE)
    if sorted(names) != sorted(PREFIX + name for name in CASES):
        raise ValueError("Probe names differ from the review mapping")
    mapping = {}
    for probe, (short_names, note) in CASES.items():
        for key in short_names.split():
            if key in mapping or key in UNSUPPORTED:
                raise ValueError("Duplicate case " + key)
            mapping[key] = (PREFIX + probe, note)
    with SCREEN.open(encoding="utf-8", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["pattern"] == "format_operation_writer"]
    result = []
    for row in rows:
        key = row["method"].rsplit(".test_", 1)[-1]
        if key in UNSUPPORTED:
            result.append((row["method"], "", "unsupported", UNSUPPORTED[key]))
        else:
            probe, note = mapping.pop(key)
            result.append((row["method"], probe, "supplemental", note))
    if mapping or len(rows) != 44 or len({r[0] for r in result}) != len(rows):
        raise ValueError("Operation-writer review inventory changed")
    return result


def verify(report, status, mode):
    expected = {"briar." + PREFIX + name for name in CASES}
    checks = {"passed": len(expected), "executed": len(expected), "picked": len(expected),
              "ok": True, "failed": 0, "skipped": 0, "omitted": 0, "refused": 0, "cached": 0,
              "exit_code": 0, "sanitizer": "asan" if mode == "asan" else "none",
              "requested_engine": "native" if mode == "asan" else "release"}
    if status or any(report[k] != v for k, v in checks.items()):
        raise ValueError(f"{mode} results did not meet the probe requirements")
    for choice in report["choices"]:
        expected.remove(choice["name"])
        observation = choice["observation"]
        if (choice["cached"] or choice["path"] != UNIT or choice["refusal"] or
                observation["stop"] != "Complete" or observation["ran"] < 1):
            raise ValueError(f"Unverified probe {choice['name']}")
    if expected:
        raise ValueError(f"Missing probes {sorted(expected)}")


def run(folder):
    folder.mkdir(parents=True)
    rows = coverage()
    with (folder / "cases.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("method", "probe", "scope", "evidence_limit"))
        writer.writerows(rows)
    summary = {"source_sha256": ports.evidence_hash(), "probe_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
               "parity_credit": 0, "screened_rows": len(rows), "unsupported": len(UNSUPPORTED), "modes": {}}
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    with tempfile.TemporaryDirectory(prefix="briar-migration-probes-") as tmp:
        work = Path(tmp)
        files = [p for p in FRAMEWORK.glob("*.blood") if not p.name.endswith("_tests.blood")]
        files.extend(FRAMEWORK / p for p in ("package.lock", "blood-lint.json", "native/libsodium.so", "native/libbriar_crypto.so"))
        for path in files:
            dest = work / path.relative_to(FRAMEWORK)
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, dest)
        shutil.copyfile(SOURCE, work / UNIT)
        summary["input_sha256"] = ports.evidence_hash(work)
        subprocess.run(["blood", "pkg", "fetch"], cwd=work, env=env, check=True)
        for mode in ("release", "asan"):
            raw = folder / (mode + ".json")
            with raw.open("xb") as stream, (folder / (mode + ".log")).open("xb") as log:
                result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode,
                                         UNIT, "--json"], cwd=work, env=env, stdout=stream, stderr=log)
            data = raw.read_bytes()
            report = json.loads(data)
            verify(report, result.returncode, mode)
            if ports.evidence_hash(work) != summary["input_sha256"]:
                raise ValueError("Private workspace changed during tests")
            summary["modes"][mode] = {"passed": report["passed"], "report_sha256": hashlib.sha256(data).hexdigest()}
            print(mode, report["passed"], "supplemental migration probes passed")
    if summary["source_sha256"] != ports.evidence_hash() or summary["probe_sha256"] != hashlib.sha256(SOURCE.read_bytes()).hexdigest():
        raise ValueError("Source changed during tests")
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True, help="New evidence directory")
    args = parser.parse_args()
    output = args.reports.resolve()
    if output.is_relative_to(FRAMEWORK):
        parser.error("Choose a directory outside the framework")
    run(output)
