"""Reproduce the test runner negative controls on Linux with Python 3.11+.

Run python3 scripts/runner_controls.py framework /tmp/runner-evidence
with a new evidence directory. All production changes are made in a temporary
copy. Each round runs the same complete set of native test files.
"""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

# Bind controls to the tested runner revision. Recheck affected behavior
# before updating any digest, including when a test file changes.
EXPECTED = {
    "runner_case_database.blood": "10b9b829d7ad34b004b44d1904da9a2f0e56909292a3054446e7c9be13ce2093",
    "runner_case_database_tests.blood": "e1b7083d33480b707caf8297f87b1cc2043e16ba91b096d3a0e0f9c2553cf5eb",
    "runner_database_plan.blood": "c746c6706c6b171da598e9225f851656bb1f0ee75c6e4354d060f784cafb01ac",
    "runner_databases.blood": "3e616095dadf069b79ee069168d5a285d67913fba8f3877c38c4b9ce17900aa2",
    "runner_databases_tests.blood": "4ef778a027eb151e1d3612fa9577ee262f61f7c84f31497803c60ccaa7d3ddcd",
    "runner_diagnostics.blood": "5e93289cffc58ec85d32e6d9e1a9fa9086f1235585b2a36aa719dd1ef55f9a23",
    "runner_diagnostics_tests.blood": "dda2f5953c5604113fec6f92858d4f3d7e4a1ac768593b71b39b35430c968344",
    "runner_events.blood": "5c40b0aa213c64fb39086325e6d23befc2d487d87eb884b8e1561248751a8f4a",
    "runner_transport.blood": "30a3b9dab203b605286ace165a7bb38153e8f6d23c9be570df4647400314e620",
    "runner_transport_tests.blood": "b4f43c4f6500df4ab01644bfc039a4d57f8fc06ed22bb755a0573642423e5af3",
}
SUITES = [name for name in EXPECTED if name.endswith("_tests.blood")]
COMMAND = ["blood", "test", "--frozen", "--engine", "native", *SUITES, "--json"]
CASES = {
    # Skipping the rename leaks the test name into a retained connection.
    "keepdb": (
        "runner_databases.blood",
        "        runner_db_name(mut run.connections,alias,old_name)\n",
        "",
        "runner_databases_tests.blood:79",
        {"test_runner.tests.SetupDatabasesTests.test_destroy_test_db_restores_db_name"},
    ),
    # Inverting the reset flag leaves persisted AUTOINCREMENT values in place.
    "sequences": (
        "runner_databases.blood",
        "if options.reset_sequences && !targets.is_empty() {",
        "if !options.reset_sequences && !targets.is_empty() {",
        "runner_case_database_tests.blood:41",
        {
            "test_runner.tests.AutoIncrementResetTest.test_autoincrement_reset1",
            "test_runner.tests.AutoIncrementResetTest.test_autoincrement_reset2",
        },
    ),
    # Emitting an empty value for a process-local callback corrupts the packet.
    "attributes": (
        "runner_transport.blood",
        "if (try attr.export()) is .Ok(value) { values.insert(name.clone(),value.clone()) }",
        (
            "if (try attr.export()) is .Ok(value) { values.insert(name.clone(),value.clone()) } "
            'else { values.insert(name.clone(),"") }'
        ),
        "runner_transport_tests.blood:70",
        {"test_utils.test_testcase.TestSimpleTestCase.test_is_picklable_with_non_picklable_properties"},
    ),
    # Reinstalling an active process handler must not go unnoticed.
    "diagnostics": (
        "runner_diagnostics.blood",
        "if !is_enabled() && requested {",
        "if requested {",
        "runner_diagnostics_tests.blood:19",
        {"test_runner.test_discover_runner.DiscoverRunnerTests.test_faulthandler_already_enabled"},
    ),
}


def inputs(project):
    for name, digest in EXPECTED.items():
        path = project / name
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected runner input: {name}")
    names = [
        f"briar.{test}"
        for name in SUITES
        for test in re.findall(
            r'^test "([^"]+)" \{', (project / name).read_text(encoding="utf-8"), re.MULTILINE
        )
    ]
    if len(names) != 23 or len(set(names)) != len(names):
        raise ValueError("Unexpected or duplicate native tests")
    return set(names)


def verify(report, names, expected, code, site=""):
    if (
        report["requested_engine"] != "native"
        or not re.fullmatch(r"[a-f0-9]{64}", report["evaluated"])
        or report["picked"] != len(names)
        or report["refusals"]
        or report["exclusions"]
    ):
        raise ValueError("Incomplete, stale or non-native test selection")
    seen = set()
    failed = set()
    for item in report["choices"]:
        name = item["name"]
        obs = item["observation"]
        if (
            name in seen
            or name not in names
            or item["path"] not in SUITES
            or item["cached"]
            or item["reason"] != "Direct"
            or obs["ran"] != 1
            or obs["engine"] != "native"
        ):
            raise ValueError(f"Unexpected native execution: {name}")
        seen.add(name)
        if obs["stop"] == "Complete":
            continue
        # Native assertions in helpers and in direct test bodies have
        # different diagnostic prefixes. Require the exact source line.
        first = obs.get("detail", "").partition("\n")[0]
        direct = first.startswith("blood failure: assert failed in ") and first.endswith(f"({site})")
        helper = first.startswith("blood trap: assertion_failed in ") and first.endswith(f" at {site}")
        if obs["stop"] != "Failed" or not site or not (direct or helper):
            raise ValueError(f"Expected an assertion at {site} for {name}, got {obs['stop']}")
        failed.add(name)
    if failed != expected or seen != names:
        raise ValueError(f"Wrong failures or missing tests: {failed}, {names - seen}")
    if code != int(bool(expected)) or report["exit_code"] != code or report["ok"] is not (code == 0):
        raise ValueError(f"Unexpected native test status: {code}")
    counts = {
        "executed": len(names),
        "passed": len(names) - len(failed),
        "failed": len(failed),
        "skipped": 0,
        "refused": 0,
        "cached": 0,
        "omitted": 0,
    }
    if any(report[k] != n for k, n in counts.items()):
        raise ValueError("Stale, skipped or incomplete results")
    return counts


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def execute(project, target):
    env = dict(os.environ, BLOOD_JOBS="2", BLOOD_NO_VERDICT_CACHE="1")
    version = subprocess.check_output(["blood", "--version"], text=True)
    (target / "commands.txt").write_text(
        "BLOOD_JOBS=2 BLOOD_NO_VERDICT_CACHE=1 " + " ".join(COMMAND) + "\n" + version, encoding="utf-8"
    )
    (target / "inputs.sha256").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in EXPECTED.items()), encoding="utf-8"
    )
    (target / "script.sha256").write_text(
        sha256(Path(__file__).read_bytes()).hexdigest() + "  scripts/runner_controls.py\n", encoding="utf-8"
    )
    with (target / "status.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "phase",
                "utc_start",
                "utc_end",
                "source",
                "sha256",
                "exit",
                "executed",
                "passed",
                "failed",
                "skipped",
                "refused",
                "cached",
                "omitted",
                "evaluated",
                "site",
                "assertions",
            ]
        )
        for phase in ("baseline", *CASES, "restored"):
            names = inputs(project)
            expected = set()
            name = digest = site = ""
            if phase in CASES:
                name, before, after, site, methods = CASES[phase]
                expected = {"briar.django " + method for method in methods}
                path = project / name
                original = path.read_bytes()
                if name not in EXPECTED or name in SUITES or original.count(before.encode()) != 1:
                    raise ValueError(f"Expected exactly one production site: {phase}")
                changed = original.replace(before.encode(), after.encode())
                digest = sha256(changed).hexdigest()
                patch = unified_diff(
                    original.decode().splitlines(True),
                    changed.decode().splitlines(True),
                    "a/framework/" + name,
                    "b/framework/" + name,
                )
                (target / f"{phase}.patch").write_text("".join(patch), encoding="utf-8")
            try:
                if phase in CASES:
                    path.write_bytes(changed)
                start = now()
                output = target / f"{phase}.json"
                with output.open("xb") as out, (target / f"{phase}.stderr").open("xb") as err:
                    result = subprocess.run(
                        COMMAND, check=False, cwd=project, stdout=out, stderr=err, env=env, timeout=600
                    )
                stop = now()
                report = json.loads(output.read_bytes())
                counts = verify(report, names, expected, result.returncode, site)
                if phase == "baseline":
                    # The compiler can keep the successful head when a mutated suite
                    # fails. Compare the actually evaluated inputs for each phase.
                    baseline = report["evaluated"]
                    compiler = report["compiler_hash"]
                elif report["compiler_hash"] != compiler or (report["evaluated"] == baseline) != (
                    phase == "restored"
                ):
                    raise ValueError(f"Unexpected compiler or evaluator input for {phase}")
                writer.writerow(
                    [
                        phase,
                        start,
                        stop,
                        name,
                        digest,
                        result.returncode,
                        *counts.values(),
                        report["evaluated"],
                        site,
                        "|".join(sorted(expected)),
                    ]
                )
                stream.flush()
                print(phase, counts, sorted(expected), flush=True)
            finally:
                if phase in CASES:
                    path.write_bytes(original)
                inputs(project)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("evidence", type=Path, help="A new directory outside the framework")
    args = parser.parse_args()
    source = args.framework.resolve(strict=True)
    target = args.evidence.resolve()
    if target.is_relative_to(source):
        parser.error("Choose an evidence directory outside the framework.")
    inputs(source)
    target.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(prefix="briar-runner-controls-") as work:
            project = Path(work) / "framework"
            shutil.copytree(
                source, project, symlinks=True, ignore=shutil.ignore_patterns(".blood", "__pycache__")
            )
            execute(project, target)
    finally:
        inputs(source)


if __name__ == "__main__":
    main()
