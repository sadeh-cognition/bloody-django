"""Replay six Django parents and check the sensitivity of 16 nested helper links.

The private native suite copies the actual parent assertions. Each negative
copy changes a single registered gate or bypasses a delegated callback.
A failure in a count check or anywhere except the original parent assertion
invalidates a mutation. These observations confer no extra method credit.
"""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import replay_consumers as replay
from runner_fixture_controls import FRAMEWORK, REVIEW, SOURCES, extract

CONTROL = "nested_runner_controls_tests.blood"
DELEGATE = "test_runner.test_discover_runner.DiscoverRunnerTests.run_suite_with_runner.MyRunner.test_runner"


def links():
    with REVIEW.open(encoding="utf-8", newline="") as stream:
        index = {r["method"]: r["parents"].split(" | ") for r in csv.DictReader(stream)
                 if r["method"] == DELEGATE or r["method"].startswith((
                     "test_utils.tests.SkippingClassTestCase.", "test_utils.tests.SkippingTestCase."))}
    if len(index) != 15 or sum(map(len, index.values())) != 16 or len(set(sum(index.values(), []))) != 6:
        raise ValueError("Review nested helpers for this Django version")
    return index


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected exactly one occurrence of {old}")
    return text.replace(old, new)


def line_at(text, marker):
    hits = [n for n, line in enumerate(text.splitlines(), 1) if marker in line]
    if len(hits) != 1:
        raise ValueError(f"Expected one parent assertion containing {marker}")
    return hits[0]


def counted(case, definition, parent, before, change):
    """Instrument the selected operation, leaving all outcome assertions in force."""
    case = case.replace(' {\n', ' {\n    let observed: u64 = 0\n', 1)
    short = definition.rsplit(".", 1)[1]
    expected = before
    if short.startswith("test_func"):
        index = int(short[9:] or "1") - 1
        segment = f'let attempt{index} = try gate.run(|| {{ fail TestingIssue.Value("raised") }})'
        case = once(case, segment, segment.replace("fail TestingIssue", "observed += 1; fail TestingIssue"))
        if change:
            # Turn a skipped body into an invoked one or vice versa. Flipping
            # just the decorator is insufficient for mixed feature lists.
            expected = 1 - before
            rule = ".SkipIf" if parent.endswith("_if_db_feature") else ".SkipUnless"
            feature = "__class__" if bool(expected) == (rule == ".SkipUnless") else "notprovided"
            lines = case.splitlines()
            at = line_at(case, f"let attempt{index} = ") - 2
            if "gate.rules = " not in lines[at] or rule not in lines[at]:
                raise ValueError("Wrong decorator occurrence")
            lines[at] = re.sub(r"features: \[.*?\]", f'features: ["{feature}"]', lines[at])
            case = "\n".join(lines)
        assertion = f"assert attempt{index} is "
        reason = "Invert the gate decision by replacing this callable's feature list."
    elif short == "test_foo":
        if change:
            expected = 1
            mode = "SkipIf" if parent.endswith("_if_db_feature") else "SkipUnless"
            case = once(case, 'gate.rules = [TestingFeatureRule { mode: .' + mode + ',features: ["missing"] }]',
                        "gate.rules = []")
        # This parent checks permission without invoking test_foo. Use the
        # exact same gate for a separate, counted invocation.
        case = once(case, "let result = try gate.check()", """let result = try gate.check()
    let check_body = try gate.run(|| { observed += 1 })
    assert check_body == result""")
        assertion = "assert result == "
        reason = "Drop the decorator. A separate invocation checks whether the same gate admits the body."
    elif short == "test_assertion_error":
        if change:
            expected = 1
            case = once(case, 'rules: [TestingFeatureRule { mode: .SkipIf,features: ["missing"] }]', "rules: []")
        case = once(case, "gate.run(|| {})", "gate.run(|| { observed += 1 })")
        assertion = "assert result == "
        reason = "Remove the class database restriction so the empty body runs."
    elif short in ("test_dummy", "test_will_be_skipped"):
        active = short == "test_dummy"
        condition = "attempts == 1" if active else "attempts > 1"
        case = once(case, "invoked += 1", f"invoked += 1; if {condition} {{ observed += 1 }}")
        if change:
            expected = 1 - before
            if active:
                case = once(case, '.SkipUnless,features: ["__class__"]', '.SkipUnless,features: ["missing"]')
            else:
                case = once(case, "let inherited = skipped.clone()", "skipped.rules = []\n    let inherited = skipped.clone()")
        assertion = "assert attempts == "
        reason = ("Require a missing feature on the active class." if active else
                  "Clear base class gates but keep the inherited class's own skip rule.")
    elif definition == DELEGATE and parent.endswith("test_run_suite_logs_seed"):
        raw = 'assert runner.run_with(|| { runner_args_fake() })? == "<fake-result>"'
        body = "observed += 1; runner_args_fake()"
        if change:
            expected = 1
            body = 'if option == .Seed(2) { .Ok("removed") } else { observed += 1; runner_args_fake() }'
        replacement = ('let returned = runner.run_with(|| { ' + body + ' })?\n'
                       f'            if option == .Seed(2) {{ assert observed == {expected} }}\n'
                       '            assert returned == "<fake-result>"')
        case = once(case, raw, replacement)
        reason = "Bypass the delegated runner only on the seeded invocation."
        return case, "assert runner.run_with(", "assert returned == ", expected, reason
    elif definition == DELEGATE and parent.endswith("test_run_suite_logs_seed_exception"):
        if change:
            expected = 0
            case = once(case, "discovery_exception()", 'let omitted: Result<str,RunnerError> = .Ok("removed"); omitted')
        else:
            case = once(case, "discovery_exception()", "observed += 1; discovery_exception()")
        assertion = "assert result is "
        reason = "Bypass the callback throwing the expected exception."
    else:
        raise ValueError(f"Unexpected nested definition {definition}")
    case = once(case, assertion, f"assert observed == {expected}\n    " + assertion)
    return case, assertion, assertion, expected, reason


def generate(project, counts, index):
    sources = {f: (FRAMEWORK / f).read_text(encoding="utf-8")
               for f in ("testing_case_tests.blood", "runner_discovery_tests.blood", "runner_options_tests.blood")}
    controls = "namespace briar\n"
    expected = {}
    for helper, parents in sorted(index.items()):
        for parent in sorted(parents):
            signature = 'test "django ' + parent + '"'
            filename, first, case = extract(sources, signature)
            for phase in ("preserve", "mutate"):
                name = phase + " " + helper + " via " + parent.rsplit(".", 1)[1]
                before = counts[helper, parent]
                body, original, changed, observed, reason = counted(case, helper, parent, before, phase == "mutate")
                if (before == observed) != (phase == "preserve"):
                    raise ValueError(f"Wrong count transition for {name}")
                body = once(body, signature, 'test "' + name + '"')
                controls += "\n"
                target_line = controls.count("\n") + line_at(body, changed)
                controls += body + "\n"
                expected["briar." + name] = (target_line, helper, parent, "framework/" + filename, first,
                                              first + line_at(case, original) - 1, before, observed, reason)
    (project / CONTROL).write_text(controls, encoding="utf-8")
    return expected


def validate(verdict, code, expected):
    if (len(expected) != 32 or code != 1 or verdict["ok"] or verdict["exit_code"] != code
            or verdict["executed"] != 32 or verdict["picked"] != 32 or len(verdict["choices"]) != 32
            or verdict["failed"] != 16 or verdict["passed"] != 16
            or any(verdict[k] for k in ("cached", "skipped", "omitted", "refused"))):
        raise ValueError("Expected 16 passing positive controls and 16 rejected mutations")
    seen = set()
    for test in verdict["choices"]:
        name = test["name"]
        obs = test["observation"]
        if (name in seen or name not in expected or test["cached"] or test["reason"] != "Direct"
                or obs["engine"] != "release" or obs["ran"] != 1 or test["path"] != CONTROL):
            raise ValueError(f"Unexpected nested execution {name}")
        seen.add(name)
        line, helper, parent, filename, first, site, baseline, after, reason = expected[name]
        if name.startswith("briar.preserve "):
            if obs["stop"] != "Complete":
                raise ValueError(f"Unchanged parent failed for {helper}")
            continue
        detail = obs.get("detail", "").partition("\n")[0]
        if (obs["stop"] != "Failed" or not detail.startswith("blood failure: assert failed in ")
                or not detail.endswith(f"({CONTROL}:{line})")):
            raise ValueError(f"Expected parent assertion at line {line}, got {detail}")
        yield helper, parent, filename, first, site, baseline, baseline, after, reason


def run(archive, target):
    target.mkdir(mode=0o700)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    index = links()
    with tempfile.TemporaryDirectory(prefix="briar-nested-") as work:
        root = replay.extract(archive, Path(work))
        counts = replay.run(root, target, "nested", index)
        project = Path(work) / "native"
        project.mkdir()
        digests = []
        for name in (*SOURCES, "testing_case.blood", "testing_case_tests.blood"):
            data = (FRAMEWORK / name).read_bytes()
            # Copy the four selected testing_case tests by source in generate().
            # Other tests in that file use additional application dependencies.
            if name != "testing_case_tests.blood":
                output = project / name
                output.parent.mkdir(exist_ok=True)
                output.write_bytes(data)
            digests.append(f"{sha256(data).hexdigest()}  framework/{name}\n")
        (target / "inputs.sha256").write_text("".join(digests), encoding="utf-8")
        expected = generate(project, counts, index)
        shutil.copyfile(project / CONTROL, target / CONTROL)
        subprocess.run(["blood", "pkg", "fetch"], cwd=project, check=True, env=env)
        verdict = target / "verdict.json"
        with verdict.open("xb") as out:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--release", CONTROL,
                                     "--json"], cwd=project, stdout=out, env=env, timeout=600)
        rows = sorted(validate(json.loads(verdict.read_bytes()), result.returncode, expected))
        with (target / "nested-runner.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("helper", "parent", "file", "test_line", "failed_assertion_line",
                             "django_calls", "native_before", "native_after", "mutation"))
            writer.writerows(rows)
        print(f"{len(rows)} matched positive controls. Every mutation changed the count and failed its parent assertion.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    args = parser.parse_args()
    destination = args.reports.resolve()
    if destination.is_relative_to(FRAMEWORK):
        parser.error("Choose an evidence directory outside the framework")
    run(args.archive.resolve(), destination)
