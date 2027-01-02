"""Verify runner controls against the current Blood sources and recorded observations.

With no arguments this checks the stored links and regenerates the control
sources in a temporary directory. Add --fixtures and --nested to validate
the raw outputs of runner_fixture_controls.py and runner_nested_controls.py.
The manifest detects stale inputs. It does not authenticate a build.
"""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import runner_fixture_controls as fixtures
import runner_nested_controls as nested

AUDITS = fixtures.REVIEW.parent
PROOF = AUDITS / "runner-evidence.csv"
COLUMNS = ("suite", "generator_sha256", "inputs_sha256", "controls_sha256", "matrix_sha256", "verdict_sha256")
NESTED_COLUMNS = ("helper", "parent", "file", "test_line", "failed_assertion_line", "django_calls",
                  "native_before", "native_after", "mutation")
FIXTURE_COLUMNS = ("fixture", "parent", "file", "test_line", "failed_assertion_line")


def records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def normalized(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def digest(data):
    return sha256(data).hexdigest()


def generator_digest(module):
    paths = [Path(fixtures.__file__)]
    if module is nested:
        paths.extend([Path(nested.__file__), Path(nested.replay.__file__),
                      fixtures.ROOT / "compatibility/consumer_reference.py",
                      fixtures.ROOT / "compatibility/uv.lock"])
    parts = [f"{path.name} {digest(normalized(path))}\n" for path in paths]
    return digest("".join(parts).encode())


def source_manifest(project, module):
    names = list(fixtures.SOURCES)
    if module is nested:
        names.extend(["testing_case.blood", "testing_case_tests.blood"])
    checks = []
    for name in names:
        data = normalized(fixtures.FRAMEWORK / name)
        dest = project / name
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(data)
        checks.append(f"{digest(data)}  framework/{name}\n")
    return "".join(checks).encode()


def fixture_plan(project, matrix):
    """Translate recorded original line numbers back to generated parent copies."""
    expected, lines = fixtures.generate(project)
    rows = []
    for row in records(matrix):
        name = "briar.remove " + row["method"]
        fixture, parent, filename, line, _, start = expected[name]
        signature = 'test "django ' + parent + '"'
        current = (project / filename).read_text(encoding="utf-8")
        _, first, case = fixtures.extract({filename: current}, signature)
        site = int(row["failed_assertion_when_removed"])
        offset = site - first
        if (row["control_parent"] != parent or row["blood_file"] != "framework/" + filename
                or int(row["test_line"]) != first or first != line
                or not 0 < offset < len(case.splitlines()) - 1
                or not case.splitlines()[offset].lstrip().startswith("assert ")
                or not lines[start + offset - 1].lstrip().startswith("assert ")
                or (row["positive"], row["negative"]) != ("passed", "assertion failed")):
            raise ValueError(f"Stale runner assertion for {fixture}")
        rows.append((fixture, parent, "framework/" + filename, first, site))
    if len(rows) != 31 or {r[0] for r in rows} != {v[0] for v in expected.values()}:
        raise ValueError("Incomplete runner fixture matrix")
    return (expected, lines), sorted(rows)


def nested_plan(project, matrix, report):
    links = nested.links()
    keys = {(name, parent) for name, parents in links.items() for parent in parents}
    matching = [r for r in records(AUDITS / "helper-observations.csv") if r["helper"] in links]
    counts = {(r["helper"], r["parent"]): int(r["entries_during_parent"]) for r in matching}
    if set(counts) != keys or len(matching) != len(keys):
        raise ValueError("Inconsistent nested helper links")
    expected = nested.generate(project, counts, links)
    rows = []
    for name, entry in expected.items():
        if name.startswith("briar.mutate "):
            _, helper, parent, filename, first, site, baseline, after, reason = entry
            rows.append((helper, parent, filename, first, site, baseline, baseline, after, reason))
    rows.sort()
    if len(rows) != 16 or records(matrix) != [dict(zip(NESTED_COLUMNS, map(str, r))) for r in rows]:
        raise ValueError("Nested counts, mutations or assertions differ from their current parents")
    if report:
        calls = sorted([name, parent, count] for (name, parent), count in counts.items() if count)
        actual = json.loads((report / "nested-events.json").read_bytes())
        observed = sorted((r["runtime_name"], r["defining_method"], r["python"])
                          for r in records(report / "nested-outcomes.csv"))
        if (sorted(actual["calls"]) != calls or actual["constructed"]
                or observed != sorted((p, p, "passed") for p in {p for _, p in keys})):
            raise ValueError("Raw Django outcomes or nested call counts changed")
    return (expected,), rows


def raw_verdict(module, report, plan, rows):
    raw = (report / "verdict.json").read_bytes()
    verdict = json.loads(raw)
    if (verdict["requested_engine"] != "release" or verdict["sanitizer"] != "none"
            or verdict["release"] is not True or verdict["listing"] or verdict["exclusions"]
            or verdict["refusals"] or verdict["head"] != verdict["evaluated"]):
        raise ValueError("Unexpected native runner configuration")
    if sorted(module.validate(verdict, 1, *plan)) != rows:
        raise ValueError("Native runner assertions differ from the committed matrix")
    for test in verdict["choices"]:
        obs = test["observation"]
        if test["engine"] != "release" or test["refusal"] or obs["budget_reached"]:
            raise ValueError("Unexpected runner disposition")
        if obs["stop"] == "Failed":
            prefix = "blood failure: assert failed in briar:" + test["name"] + " ("
            if not obs["detail"].startswith(prefix):
                raise ValueError(f"Failure belongs to another test: {test['name']}")
    return digest(raw)


def measure(module, report, stored):
    matrix = AUDITS / ("runner-fixtures.csv" if module is fixtures else "nested-runner.csv")
    script = Path(module.__file__)
    with tempfile.TemporaryDirectory(prefix="briar-check-runner-") as work:
        project = Path(work)
        sums = source_manifest(project, module)
        if module is fixtures:
            plan, rows = fixture_plan(project, matrix)
            if report:
                recorded = records(report / "assertions.csv")
                if recorded != [dict(zip(FIXTURE_COLUMNS, map(str, r))) for r in rows]:
                    raise ValueError("Fixture assertion export differs from the committed matrix")
        else:
            plan, rows = nested_plan(project, matrix, report)
            if report and records(report / matrix.name) != records(matrix):
                raise ValueError("Nested runner export differs from the committed matrix")
        code = normalized(project / module.CONTROL)
        if report:
            if normalized(report / "inputs.sha256") != sums or normalized(report / module.CONTROL) != code:
                raise ValueError(f"Changed inputs or generated controls in {report}")
            verdict = raw_verdict(module, report, plan, rows)
        else:
            verdict = stored["verdict_sha256"]
            if len(verdict) != 64 or set(verdict) - set("0123456789abcdef"):
                raise ValueError("Invalid stored native verdict hash")
        return (script.stem, generator_digest(module), digest(sums), digest(code), digest(normalized(matrix)), verdict)


def verify(fixture_reports=None, nested_reports=None, export=None):
    if bool(fixture_reports) != bool(nested_reports) or export and not fixture_reports:
        raise ValueError("Provide both report directories for raw verification or export")
    stored = [] if export else records(PROOF)
    if not export and len(stored) != 2:
        raise ValueError("Expected two runner evidence records")
    pairs = ((fixtures, fixture_reports), (nested, nested_reports))
    computed = [measure(module, path, None if export else stored[i]) for i, (module, path) in enumerate(pairs)]
    if export:
        with export.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows(computed)
    elif stored != [dict(zip(COLUMNS, row)) for row in computed]:
        raise ValueError("Runner evidence changed. Replay both controls and inspect their outputs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, help="Raw runner_fixture_controls.py reports")
    parser.add_argument("--nested", type=Path, help="Raw runner_nested_controls.py reports")
    parser.add_argument("--export", type=Path, help="Write a new manifest after raw verification for separate review")
    args = parser.parse_args()
    verify(args.fixtures, args.nested, args.export)
    print("Verified 31 fixture controls and 16 nested links against " +
          ("both raw runs." if args.fixtures else "the stored manifest and regenerated source."))
