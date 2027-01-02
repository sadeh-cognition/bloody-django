"""Verify independent sensitivity of the 14 formerly identical Blood ports.

Run python3 -B scripts/check_pair_mutations.py --reports /tmp/briar-pair-mutations.
The two diagnostic rounds introduce complementary defects in private copies.
Each must fail precisely one example per pair. They add no parity credit.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import repeated_bodies

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
from control_pairs import PAIRS
import port_status as ports


# Each mutation is a unique replacement in the implementation. All 14
# native tests run unchanged on both sides. A mismatch fails the experiment.
A = [
    ("formset_present_renderer.blood",
     "if override is .Some(renderer) { return renderer.clone() }",
     "if override is .Some(renderer) && config.renderer_factory.is_none() { return renderer.clone() }"),
    ("template_i18n.blood",
     'data.set("bidi", if info.bidi { "True" } else { "False" })',
     'data.set("bidi", "False")'),
    ("forms_formats.blood", 'if locale == "de"', 'if locale == "disabled-de"'),
    ("forms_formats.blood", 'if locale == "nl"', 'if locale == "disabled-nl"'),
    ("signals.blood",
     "        if entry.sender is .Some(filter) && filter != sender { continue }",
     "        // Sender filter intentionally removed for this test."),
    ("db_resolve.blood",
     "if mode == .GetOrCreate { return ResolvedRow { id, row: move existing, created } }",
     "if !created { return ResolvedRow { id, row: move existing, created } }"),
]
B = [
    ("formset_present_renderer.blood",
     "if options.template_name.is_empty() { renderer.form_template_name.clone() }",
     "if options.template_name.is_empty() && options.renderer_factory.is_some() { renderer.form_template_name.clone() }"),
    ("template_library.blood",
     "TemplateItem { text: arg.text.clone(), kind: arg.kind.clone(), safe: arg.safe }",
     'TemplateItem { text: arg.text.replace(" ",""), kind: arg.kind.clone(), safe: arg.safe }'),
    ("forms_temporal.blood",
     'let clocks = ["%H:%M", "%H:%M:%S", "%H:%M:%S.%f"]',
     'let clocks = ["%H:%M", "%H:%M:%S"]'),
    ("forms_temporal.blood",
     "    if hour > 23 || minute > 59 || second > 59 { return .None }",
     '    if format.starts_with("%m/") && month == 2 && day > 28 { return .None }\n'
     "    if hour > 23 || minute > 59 || second > 59 { return .None }"),
    ("signals.blood",
     "signal_dispatch(signal, sender, event, mut state, false)",
     "signal_dispatch(signal, sender, event, mut state, true)"),
    ("db_resolve.blood",
     "ResolvedRow { id, row, created }", "ResolvedRow { id, row, created: false }"),
]

# Require an assertion at the intended location. The date and time guards
# compare the actual Django-derived values in forms_input_formats_tests.
FIRST = {
    PAIRS["renderer"][0]: 'assert explicit.contains("first_name")',
    PAIRS["languages"][1]: "assert actual == step.expected",
    PAIRS["sender"][0]: 'assert signal.send_robust("self","ignored",mut calls).is_empty()',
    PAIRS["savepoint"][0]: 'assert q.model.get(mut db, 1)? == .Some(["1", "Different"])',
    **{PAIRS[key][1]: "let .Ok(control) = regional.field.validate(" for key in ("time", "date", "datetime")},
}
SECOND = {
    PAIRS["renderer"][1]: 'assert first.with_renderer(FormRenderOptions {},.Some(second)).render()?',
    PAIRS["languages"][0]: 'assert args.len() == 1 && args[0].text == "x y"',
    PAIRS["sender"][1]: "assert more.len() == 2",
    PAIRS["savepoint"][1]: "assert next.created && next.id == 2",
    **{PAIRS[key][0]: "let .Ok(control) = bound.field.validate(" for key in ("time", "date", "datetime")},
}
BLOCK = re.compile(r'^test "([^"]+)" \{.*?^\}$', re.MULTILINE | re.DOTALL)
PREFIX = "briar.django "


def names():
    rows = repeated_bodies.shared_baseline(ports.FILES)
    suites = {row["method"]: Path(row["source"]).name for row in rows}
    if set(suites) != FIRST.keys() | SECOND.keys() or len(suites) != 14:
        raise ValueError("Unexpected baseline for paired negative controls")
    for pair in PAIRS.values():
        if len(set(pair) & FIRST.keys()) != 1 or len(set(pair) & SECOND.keys()) != 1:
            raise ValueError(f"Unpaired prediction for {pair}")
    return suites


def prepare(target, suites):
    """Use core source, helpers and only the 14 selected test declarations."""
    target.mkdir()
    source = ports.FRAMEWORK
    paths = [p for p in source.glob("*.blood") if not p.name.endswith("_tests.blood")]
    paths.extend(source / n for n in ("package.lock", "blood-lint.json", "native/libsodium.so",
                                      "native/libbriar_crypto.so"))
    for path in paths:
        dest = target / path.relative_to(source)
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, dest)
    kept = set()

    def select(match):
        if not match[1].startswith("django ") or match[1][7:] not in suites:
            return ""
        method = match[1][7:]
        if method in kept or suites[method] != filename:
            raise ValueError(f"Duplicate or relocated test {method}")
        kept.add(method)
        return match[0]

    for filename in sorted(set(suites.values())):
        text = (source / filename).read_text(encoding="utf-8")
        (target / filename).write_text(BLOCK.sub(select, text), encoding="utf-8")
    if kept != suites.keys():
        raise ValueError(f"Missing test declarations {suites.keys() - kept}")


def change(work, replacements):
    for name, old, new in replacements:
        path = work / name
        text = path.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise ValueError(f"Review mutation for {name}")
        path.write_text(text.replace(old, new), encoding="utf-8")


def verify(work, report, suites, mode, failures, code):
    engine = "release" if mode == "release" else "native"
    expected = {
        "requested_engine": engine, "release": mode == "release", "scope": "Workspace",
        "sanitizer": "none" if mode == "release" else mode,
        "picked": len(suites), "executed": len(suites), "passed": len(suites) - len(failures),
        "cached": 0, "skipped": 0, "refused": 0, "omitted": 0, "failed": len(failures),
        "refusals": [], "exclusions": [], "exit_code": int(bool(failures)), "ok": not failures,
    }
    if code != expected["exit_code"] or any(report[k] != value for k, value in expected.items()):
        raise ValueError(f"Incorrect status or incomplete test run for {mode}")
    seen = set()
    for choice in report["choices"]:
        name = choice["name"]
        method = name.removeprefix(PREFIX)
        obs = choice["observation"]
        if (name != PREFIX + method or method not in suites or method in seen or choice["cached"]
                or choice["path"] != suites[method] or choice["engine"] != engine or obs["engine"] != engine
                or choice["reason"] != "Direct" or obs["ran"] != 1):
            raise ValueError(f"Unexpected execution of {name}")
        seen.add(method)
        if method not in failures:
            if obs["stop"] != "Complete":
                raise ValueError(f"Unexpected failure in {name}")
            continue
        detail = obs["detail"].partition("\n")[0]
        site = re.search(r"(\w+\.blood):(\d+)\)?$", detail)
        if (obs["stop"] != "Failed" or not site or site[1] != suites[method]
                or not detail.startswith(("blood failure: assert failed in ", "blood trap: assertion_failed in "))):
            raise ValueError(f"Expected an assertion failure in {name}, got {detail}")
        lines = (work / site[1]).read_text(encoding="utf-8").splitlines()
        line = int(site[2])
        if not 1 <= line <= len(lines) or failures[method] not in lines[line - 1]:
            raise ValueError(f"Unexpected assertion location for {name} at {site[0]}")
    if seen != suites.keys():
        raise ValueError(f"Missing executions {suites.keys() - seen}")
    return {"selected": len(seen), "passed": report["passed"], "assertions_failed": sorted(failures)}


ROUNDS = [
    ("release", "release", [], {}),
    ("mutant", "release", A, FIRST),
    ("mutantB", "release", B, SECOND),
    ("asan", "asan", [], {}),
]


def run(reports):
    suites = names()
    source = ports.evidence_hash()
    reports.mkdir(parents=True)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    summary = {"source_sha256": source, "parity_credit": 0, "rounds": {}}
    with tempfile.TemporaryDirectory(prefix="briar-pair-mutations-") as tmp:
        for label, mode, mutations, expected in ROUNDS:
            work = Path(tmp) / label
            prepare(work, suites)
            change(work, mutations)
            digest = ports.evidence_hash(work)
            path = reports / (label + ".json")
            with path.open("xb") as stream, (reports / (label + ".log")).open("xb") as log:
                subprocess.run(["blood", "pkg", "fetch"], cwd=work, env=env, stdout=log, stderr=log, check=True)
                result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                                        cwd=work, env=env, stdout=stream, stderr=log)
            if ports.evidence_hash(work) != digest:
                raise ValueError(f"Source changed while running {label}")
            raw = path.read_bytes()
            row = verify(work, json.loads(raw), suites, mode, expected, result.returncode)
            summary["rounds"][label] = dict(row, input_sha256=digest, report_sha256=hashlib.sha256(raw).hexdigest())
            print(f"{label} verified {row['passed']} passes and {len(expected)} predicted assertion failures")
    if ports.evidence_hash() != source:
        raise ValueError("Framework changed during mutation checks")
    (reports / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True, help="New evidence directory")
    run(parser.parse_args().reports.resolve())
