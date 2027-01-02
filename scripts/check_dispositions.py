"""Reconcile the remaining definitions and their independent controls without granting passes."""
import argparse
from collections import Counter, defaultdict
import csv
import io
import json
from pathlib import Path

import check_gis_consumer as geo
import helper_controls
import check_oracle_union as union
import replay_unconditional as skips
from check_remaining import COMPAT, FACTORY, keyed
import expected_failures as xf

AUDIT = COMPAT / "audits"
REPORT = AUDIT / "definition-verdicts.csv"
UNION = "gis_tests.geoapp.tests.GeoQuerySetTest.test_unionagg_tolerance"


def read(name):
    with (AUDIT / (name + ".csv")).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def require(condition, note):
    if not condition:
        raise ValueError(f"Stale or incomplete disposition evidence for {note}")


def controls():
    observations = read("helper-observations")
    links = {(r["helper"], r["parent"]): r for r in observations}
    require(len(observations) == len(links) == 104, "consumer links")
    covered = defaultdict(list)

    def bind(kind, helper, parent, file, line, site, calls=None):
        pair = helper, parent
        match = links.get(pair)
        require(match and (file, str(line)) == (match["parent_blood_file"], match["parent_blood_line"]), pair)
        require(calls is None or calls == match["entries_during_parent"], pair)
        require(parent not in [c[1] for c in covered[helper]] and int(site.rsplit(":", 1)[-1]) > 0, pair)
        covered[helper].append((kind, parent, site))

    for r in read("runner-fixtures"):
        name = r["method"]
        require((r["positive"], r["negative"]) == ("passed", "assertion failed"), name)
        require(r["control_parent"] in r["verified_parents"].split(" | "), name)
        bind("runner-fixtures", name, r["control_parent"], r["blood_file"], r["test_line"],
             r["failed_assertion_when_removed"], r["body_calls"])
    for r in read("nested-runner"):
        require(r["django_calls"] == r["native_before"] != r["native_after"] and r["mutation"], r["helper"])
        bind("nested-runner", r["helper"], r["parent"], r["file"], r["test_line"],
             r["failed_assertion_line"], r["django_calls"])
    _, expected = helper_controls.build()
    for r in read("helper-controls"):
        key = "briar.alter " + r["helper"]
        require(key in expected and list(r.values()) == list(map(str, expected[key][:-2])), key)
        bind("helper-controls", r["helper"], r["parent"], "framework/" + r["file"], r["line"], r["detected_at"])
    parents = geo.consumers()
    _, sites = geo.controls(parents)
    for r in read("gis-consumer"):
        name = r["parent"]
        leaf = name.rsplit(".", 1)[1]
        require(name in sites and r["helper"] == FACTORY and r["parity_credit"] == "0" and
                (r["callback"], r["alternate"], r["detected_at"]) ==
                (geo.CALLBACKS[leaf], geo.CALLBACKS[geo.alternate(leaf)], sites[name]), name)
        bind("gis-consumer", FACTORY, name, r["file"], r["line"], r["detected_at"])
    require(set(covered) == {pair[0] for pair in links} and len(covered) == 71, "71 helpers")
    require(Counter(c[0] for group in covered.values() for c in group) ==
            {"runner-fixtures": 31, "nested-runner": 16, "helper-controls": 24, "gis-consumer": 5}, "76 controls")
    require(all(len({c[0] for c in group}) == 1 for group in covered.values()), "mixed control types")
    return covered


def expected_failures():
    data = json.loads((xf.SOURCE / "expected-failures.json").read_bytes())
    require(data["source_sha256"] == xf.digest() and data["parity_credit"] == 0 and
            data["modes"] == ["release", "asan"] and data["django"] == "5.2.20", "diagnostic build")
    profiles = data["observations"]
    require(set(profiles) == {"sqlite", "postgres16", "postgres17"}, "expected failure databases")
    for profile, result in profiles.items():
        native = xf.COMMON if profile == "sqlite" else xf.ARRAYS
        require(result["native_tests"] == sorted("briar.diagnostic " + name for name in native), profile)
        signatures = result["expected_failures"]
        require(set(signatures) == native | xf.COMMON, profile)
        for name, signature in signatures.items():
            event = dict(signature, source=name, frames=[name.rsplit(".", 1)[1]])
            require(xf.validate_errors([event]) == {name: signature}, name)
    return xf.ARRAYS | xf.COMMON


def union_mismatch():
    for profile in ("xe", "free"):
        folder = AUDIT / "oracle-union" / profile
        recorded = json.loads((folder / "union.json").read_bytes())
        version = union.adapter.service.PROFILES[profile][2]
        actual = union.measured_summary(folder, profile, version, ["Django", "release", "asan"])
        require(actual == recorded and actual["reference"]["method"] == UNION and
                all(actual["matches_observed_django_vertices"].values()) and
                not any(actual["meets_django_assertion"].values()) and actual["parity_credit"] == 0,
                f"Oracle union on {profile}")
    return {UNION}


def render():
    notes = keyed(AUDIT / "remaining-review.csv")
    outstanding = keyed(COMPAT / "reports/combined-outstanding.csv")
    require(set(notes) == set(outstanding) and len(notes) == 84, "open set")
    covered = controls()
    skipped = json.loads(skips.REPORT.read_bytes())
    require(skipped == skips.summary() and len(skipped["skipped"]) == 5, "unconditional skips")
    groups = {"consumed definition": set(covered), "unconditional skip": set(skipped["skipped"]),
              "expected failure": expected_failures(), "unresolved comparison": union_mismatch()}
    for role, names in groups.items():
        require({name for name, row in notes.items() if row["classification"] == role} == names, role)
    file = io.StringIO()
    writer = csv.writer(file, lineterminator="\n")
    writer.writerow(("method", "role", "observation", "negative_controls", "evidence", "parity_credit", "review"))
    for name in sorted(notes):
        row = notes[name]
        count = 0
        if name in covered:
            count = len(covered[name])
            result = "parent detects altered input"
            evidence = "compatibility/audits/" + covered[name][0][0] + ".csv"
        elif name in skipped["skipped"]:
            result, evidence = "skipped upstream, lifecycle checked", "applicability/observations.json"
        elif name != UNION:
            result, evidence = "expected failure reproduced, native diagnostic checked", "expected/expected-failures.json"
        else:
            result, evidence = "reference vertex assertion fails", "compatibility/audits/oracle-union/"
        writer.writerow((name, row["classification"], result, count, evidence, 0, row["reviewer"]))
    return file.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    output = render()
    if args.write:
        REPORT.write_text(output, encoding="utf-8")
    require(REPORT.read_text(encoding="utf-8") == output, REPORT)
    print("71 consumed definitions, 76 negative controls, 5 skips, 7 expected failures, 1 mismatch. Zero new passes.")
