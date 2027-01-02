"""Verify that each of 31 runner fixtures affects its registered parent.

Run on Linux with the pinned Blood toolchain. Each source-derived pair uses
the same parent assertions. A private copy of the runner catalog omits one
case in the negative variant. Neither variant adds a Django passing label.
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

ROOT = Path(__file__).resolve().parents[1]
FRAMEWORK = ROOT / "framework"
REVIEW = ROOT / "compatibility/audits/remaining-review.csv"
SOURCES = (
    "package.blood", "package.lock", "blood-lint.json", "native/libsodium.so", "native/libbriar_crypto.so",
    "db_hashes.blood", "test_runner_utils_ext.blood", "runner_discovery.blood", "runner_events.blood",
    "runner_groups.blood", "runner_suite.blood", "runner_discovery_tests.blood", "runner_groups_tests.blood",
    "runner_options_tests.blood",
)
CONTROL = "fixture_controls_tests.blood"
HEADER = """namespace briar

priv fn fixture_catalog_for_control(catalog: RunnerCatalog,omit: str) -> RunnerCatalog {
    let copy = catalog.clone()
    copy.cases = []
    for item in catalog.cases {
        if item.id() != omit { copy.cases.push(item.clone()) }
    }
    copy
}
"""


def pairs():
    with REVIEW.open(encoding="utf-8", newline="") as stream:
        notes = [row for row in csv.DictReader(stream) if row["method"].startswith("test_runner_apps.")]
    if len(notes) != 31 or len({n["method"] for n in notes}) != len(notes):
        raise ValueError("Review upstream runner fixture inventory")
    for row in notes:
        method = row["method"]
        parents = row["parents"].split(" | ")
        # Prefer execution of a fixture to testing only its catalog entry.
        parent = next((p for p in parents if p.endswith(".test_durations")), parents[0])
        if not re.fullmatch(r"[a-zA-Z0-9_.]+", method) or not re.fullmatch(r"[a-zA-Z0-9_.]+", parent):
            raise ValueError("Invalid fixture or parent label")
        yield method, parent


def extract(sources, signature):
    found = []
    for filename, text in sources.items():
        marker = "\n" + signature
        if marker in text:
            at = text.index(marker) + 1
            if text.count(marker) != 1:
                raise ValueError(f"Duplicate definition {signature}")
            end = text.index("\n}", at) + 2
            found.append((filename, text[:at].count("\n") + 1, text[at:end]))
    if len(found) != 1:
        raise ValueError(f"Missing or ambiguous source for {signature}")
    return found[0]


def generate(project):
    sources = {f: (project / f).read_text(encoding="utf-8") for f in SOURCES if f.endswith("_tests.blood")}
    body = HEADER
    expected = {}
    for number, (fixture, parent) in enumerate(pairs()):
        original = f'test "django {parent}"'
        filename, line, test = extract(sources, original)
        for phase in ("preserve", "remove"):
            label = f"{phase} {fixture}"
            key = fixture if phase == "remove" else ""
            case = test.replace(original, f'test "{label}"', 1)
            if "selected_tagged(" in case:
                _, _, helper = extract(sources, "priv fn selected_tagged(")
                unique = f"tagged_control_{number}_{phase}"
                helper = helper.replace("selected_tagged(", unique + "(")
                if helper.count(".build_suite(tagged_catalog(),") != 1:
                    raise ValueError("Review tagged fixture selection")
                helper = helper.replace(".build_suite(tagged_catalog(),",
                                        f'.build_suite(fixture_catalog_for_control(tagged_catalog(),"{key}"),')
                body += "\n" + helper + "\n"
                case = case.replace("selected_tagged(", unique + "(")
            else:
                pattern = r"\.build_suite\((discovery_catalog\(\)|catalog),"
                case, count = re.subn(pattern, lambda m:
                                     f'.build_suite(fixture_catalog_for_control({m.group(1)},"{key}"),', case)
                if not count:
                    raise ValueError(f"No catalog lookup found for {parent}")
            if case.count("\n") != test.count("\n") or "assert " not in case:
                raise ValueError(f"Unexpected control body for {parent}")
            body += "\n"
            first = body.count("\n") + 1
            expected["briar." + label] = (fixture, parent, filename, line, phase, first)
            body += case + "\n"
    (project / CONTROL).write_text(body, encoding="utf-8")
    return expected, body.splitlines()


def validate(verdict, code, expected, lines):
    size = len(expected)
    if (size != 62 or code != 1 or verdict["ok"] or verdict["exit_code"] != code
            or verdict["picked"] != size or verdict["executed"] != size or len(verdict["choices"]) != size
            or verdict["failed"] != size // 2 or verdict["passed"] != size // 2
            or any(verdict[k] for k in ("cached", "skipped", "omitted", "refused"))):
        raise ValueError("Expected 31 passing positive controls and 31 failing omissions")
    seen = set()
    for test in verdict["choices"]:
        name = test["name"]
        obs = test["observation"]
        if (name in seen or name not in expected or test["cached"] or test["reason"] != "Direct"
                or obs["engine"] != "release" or obs["ran"] != 1 or test["path"] != CONTROL):
            raise ValueError(f"Unexpected fixture execution {name}")
        seen.add(name)
        fixture, parent, filename, line, phase, first = expected[name]
        if phase == "preserve":
            if obs["stop"] != "Complete":
                raise ValueError(f"Unmutated parent failed for {fixture}")
            continue
        detail = obs.get("detail", "").partition("\n")[0]
        site = re.search(re.escape(CONTROL) + r":(\d+)\)$", detail)
        if obs["stop"] != "Failed" or not detail.startswith("blood failure: assert failed in ") or not site:
            raise ValueError(f"Expected a direct parent assertion for {fixture}, got {detail}")
        at = int(site.group(1))
        if not first < at < len(lines) or not lines[at - 1].lstrip().startswith("assert "):
            raise ValueError(f"Unexpected failed line for {fixture}")
        original = (FRAMEWORK / filename).read_text(encoding="utf-8").splitlines()
        location = line + at - first
        if not original[location - 1].lstrip().startswith("assert "):
            raise ValueError(f"Failed statement missing in {parent}")
        yield fixture, parent, "framework/" + filename, line, location


def run(target):
    target.mkdir(mode=0o700)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    with tempfile.TemporaryDirectory(prefix="briar-runner-fixtures-") as work:
        project = Path(work)
        digests = []
        for name in SOURCES:
            output = project / name
            output.parent.mkdir(exist_ok=True)
            shutil.copyfile(FRAMEWORK / name, output)
            digests.append(f"{sha256(output.read_bytes()).hexdigest()}  framework/{name}\n")
        (target / "inputs.sha256").write_text("".join(digests), encoding="utf-8")
        expected, lines = generate(project)
        shutil.copyfile(project / CONTROL, target / CONTROL)
        subprocess.run(["blood", "pkg", "fetch"], cwd=project, check=True, env=env)
        verdict = target / "verdict.json"
        with verdict.open("xb") as out:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--release", CONTROL,
                                     "--json"], cwd=project, stdout=out, env=env, timeout=600)
        rows = sorted(validate(json.loads(verdict.read_bytes()), result.returncode, expected, lines))
        with (target / "assertions.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("fixture", "parent", "file", "test_line", "failed_assertion_line"))
            writer.writerows(rows)
        print(f"{len(rows)} positive controls passed. Each individual omission triggered a parent assertion.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, help="New evidence directory outside the framework")
    args = parser.parse_args()
    destination = args.reports.resolve()
    if destination.is_relative_to(FRAMEWORK):
        parser.error("Choose an evidence directory outside the framework")
    run(destination)
