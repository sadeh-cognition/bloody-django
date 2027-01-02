"""Observe the GIS decorator and test sensitivity of all five existing consumers.

Use Python 3.12 with the GIS extra and the locked Django source archive.
Only temporary workspaces receive changed callbacks. No parity credit.
"""
import argparse
import csv
from hashlib import sha256
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback
import unittest
from unittest.mock import patch

from check_remaining import COMPAT, CONSUMER_PREFIX, FACTORY, keyed
from replay_consumers import extract, gis_ports as gis, run as observe


SOURCE = "geo_validation_tests.blood"
CALLBACKS = {
    "test_mutated_attribute": "change_func_attribute",
    "test_mutated_expressions": "change_func_expressions",
    "test_mutated_expression": "change_func_expression",
    "test_mutated_expression_deep": "change_func_expression_deep",
    "test_not_mutated": "render_func_unchanged",
}
CLEAN = "test_not_mutated"
MESSAGE = "TestFunc Func was mutated during compilation."


def alternate(leaf):
    return "test_mutated_attribute" if leaf == CLEAN else CLEAN


def consumers():
    notes = keyed(COMPAT / "audits/remaining-review.csv")
    registered = notes[FACTORY]["parents"].split(" | ")
    names = sorted(CONSUMER_PREFIX + leaf for leaf in CALLBACKS)
    if sorted(registered) != names:
        raise ValueError("GIS consumer mapping changed")
    verified = gis.audit()
    rows = {name: verified[name] for name in verified if name.startswith(CONSUMER_PREFIX)}
    if sorted(rows) != names or any(file != SOURCE for file, _ in rows.values()):
        raise ValueError("GIS consumer sources changed")
    return rows


def controls(parents):
    """Retain the original tests and append one changed copy per parent."""
    source = (gis.GIS / SOURCE).read_text(encoding="utf-8")
    start = source.index("@derive(std.Eq)\npriv struct FuncArgument")
    stop = source.index('test "django gis_tests.test_checks.', start)
    # Retain the original line numbers for all five unmodified tests.
    text = "namespace briar" + "\n" * source.count("\n", 0, start) + source[start:stop]
    sites = {}
    for parent in sorted(parents):
        leaf = parent.rsplit(".", 1)[1]
        title = f'test "django {parent}"'
        at = text.index(title)
        if text.count("\n", 0, at) + 1 != parents[parent][1]:
            raise ValueError(f"Stale GIS source location for {parent}")
        body = text[at:text.index("\n}", at) + 2]
        before = f'checked_geo_compilation("TestFunc",source,{CALLBACKS[leaf]})'
        after = f'checked_geo_compilation("TestFunc",source,{CALLBACKS[alternate(leaf)]})'
        if body.count(before) != 1:
            raise ValueError(f"Missing compilation callback for {parent}")
        body = body.replace(title, f'test "alter {parent}"')
        if leaf == CLEAN:
            # The original uses '?'. Fail at a dedicated assertion only for the
            # exact mutation error. An unrelated propagated error is invalid.
            marker = f'assert message != "{MESSAGE}"'
            body = body.replace(before + "?", after + """ catch {
        GisError.ValueError(message) => {
            """ + marker + """
            fail GisError.ValueError(message.clone())
        },
        err => fail err
    }""")
        else:
            body = body.replace(before, after)
            marker = f'assert (try {after}) is .Err(.ValueError("{MESSAGE}"))'
        if body.count(marker) != 1:
            raise ValueError(f"Missing negative assertion for {parent}")
        number = text.count("\n") + body.count("\n", 0, body.index(marker)) + 1
        sites[parent] = f"{SOURCE}:{number}"
        text += body + "\n\n"
    return text, sites


def verify_native(data, status, mode, sites):
    engine = "release" if mode == "release" else "native"
    expected = {f"briar.{phase} {name}": (phase, site)
                for name, site in sites.items() for phase in ("django", "alter")}
    checks = {
        "requested_engine": engine, "release": mode == "release",
        "sanitizer": "none" if mode == "release" else mode, "scope": "Workspace",
        "picked": 10, "executed": 10, "passed": 5, "failed": 5, "exit_code": 1, "ok": False,
        "cached": 0, "skipped": 0, "refused": 0, "omitted": 0, "exclusions": [], "refusals": [],
    }
    if status != 1 or any(data[k] != value for k, value in checks.items()):
        raise ValueError(f"Expected five passes and five assertion failures under {mode}")
    choices = data["choices"]
    if len(choices) != 10 or {item["name"] for item in choices} != expected.keys():
        raise ValueError(f"Incorrect test selection under {mode}")
    for item in choices:
        name = item["name"]
        phase, site = expected[name]
        obs = item["observation"]
        if (item["path"] != SOURCE or item["cached"] or item["reason"] != "Direct"
                or item["engine"] != engine or obs["engine"] != engine or obs["ran"] != 1):
            raise ValueError(f"Invalid native execution of {name}")
        if phase == "django":
            if obs["stop"] != "Complete":
                raise ValueError(f"Failed baseline {name}")
        else:
            first = obs.get("detail", "").partition("\n")[0]
            if obs["stop"] != "Failed" or first != f"blood failure: assert failed in briar:{name} ({site})":
                raise ValueError(f"Expected the specific assertion at {site} for {name}, got {first}")


def native(work, folder, parents):
    text, sites = controls(parents)
    work.mkdir()
    for source in [gis.CORE, gis.GIS / "package.lock", *sorted(gis.GIS.glob("*.blood"))]:
        if not source.name.endswith("_tests.blood"):
            (work / source.name).write_bytes(source.read_bytes())
    for directory in (work, folder):
        (directory / SOURCE).write_text(text, encoding="utf-8")
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1", "PROJ_NETWORK": "OFF"}
    gis.build_bridge(work)
    for args in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *args], cwd=work, env=env, check=True)
    for mode in ("release", "asan"):
        if mode == "asan":
            gis.build_bridge(work, sanitize=True)
        path = folder / (mode + ".json")
        with path.open("xb") as stream:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                                    cwd=work, env=env, stdout=stream)
        verify_native(json.loads(path.read_bytes()), result.returncode, mode, sites)
    return sites


class GISResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.events = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.events[test.id()] = {"outcome": "passed"}

    def addFailure(self, test, err):
        super().addFailure(test, err)
        kind, exc, tb = err
        if kind is not AssertionError:
            raise ValueError(f"Unexpected exception type {kind}")
        self.events[test.id()] = {
            "outcome": "failure", "message": str(exc),
            "frames": [frame.name for frame in traceback.extract_tb(tb)],
        }


def django_controls(root, folder, parents):
    """Reuse the actual Django decorator, swapping one callback at a time."""
    import django
    from django.conf import settings

    libraries = {k: os.environ[k] for k in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH", "SPATIALITE_LIBRARY_PATH")
                 if k in os.environ}
    settings.configure(
        SECRET_KEY="private-gis-consumer", USE_TZ=False, INSTALLED_APPS=["django.contrib.gis"],
        DATABASES={"default": {"ENGINE": "django.contrib.gis.db.backends.spatialite", "NAME": ":memory:"}},
        **libraries,
    )
    sys.path.insert(0, str(root / "tests"))
    django.setup()
    from django.db import connection
    from django.contrib.gis.gdal.libgdal import GDAL_VERSION
    from django.contrib.gis.geos import geos_version
    from gis_tests import test_gis_tests_utils as original

    if Path(original.__file__).resolve() != root / "tests/gis_tests/test_gis_tests_utils.py":
        raise ValueError("GIS test module came from outside the locked extraction")
    with connection.cursor() as cursor:
        cursor.execute("SELECT spatialite_version()")
        spatialite = cursor.fetchone()[0]
    connection.close()
    cls = original.FuncTestMixinTests
    callbacks = {}
    for leaf in CALLBACKS:
        captured = inspect.getclosurevars(vars(cls)[leaf]).nonlocals
        func = captured["mutation_func"]
        if func.__name__ != leaf or captured["raises"] is not (leaf != CLEAN):
            raise ValueError(f"Unexpected callback or decorator intent for {leaf}")
        callbacks[leaf] = func
    rounds = {}
    for leaf in CALLBACKS:
        parent = CONSUMER_PREFIX + leaf
        modified = original.test_mutation(raises=leaf != CLEAN)(callbacks[alternate(leaf)])
        result = GISResult()
        with patch.object(cls, leaf, modified):
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(cls)
            suite.run(result)
        if (result.testsRun != 5 or result.errors or result.skipped or result.expectedFailures
                or result.unexpectedSuccesses or len(result.failures) != 1
                or result.events.keys() != parents.keys()):
            raise ValueError(f"Unexpected GIS result in {leaf}: {result.errors}")
        event = result.events[parent]
        if event["outcome"] != "failure" or "test" not in event["frames"]:
            raise ValueError(f"Wrong consumer failed in {leaf}")
        if leaf == CLEAN:
            if MESSAGE not in event["message"] or "inner" not in event["frames"]:
                raise ValueError("An unexpected mutation must be rejected by FuncTestMixin")
        elif event["message"] != "AssertionError not raised":
            raise ValueError(f"Expected missing mutation for {leaf}, got {event}")
        rounds[parent] = {"replacement": alternate(leaf), "observations": result.events}
    payload = {"django": django.get_version(), "spatialite": spatialite,
               "gdal": GDAL_VERSION, "geos": geos_version().decode(), "rounds": rounds}
    (folder / "gis-altered.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def reference(archive, work, folder, parents):
    root = extract(archive, work)
    counts = observe(root, folder, "gis", {FACTORY: sorted(parents)})
    if dict(counts) != {(FACTORY, ""): 5}:
        raise ValueError("Expected five decorator factory calls before tests")
    django_controls(root, folder, parents)


def write_summary(archive, folder, parents, sites, digest):
    if digest != gis.source_hash():
        raise ValueError("GIS inputs changed during replay")
    with (folder / "gis-consumer.csv").open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("helper", "parent", "file", "line", "callback", "alternate", "detected_at", "parity_credit"))
        for parent, (file, line) in sorted(parents.items()):
            leaf = parent.rsplit(".", 1)[1]
            writer.writerow((FACTORY, parent, "gis/" + file, line, CALLBACKS[leaf], CALLBACKS[alternate(leaf)],
                             sites[parent], 0))
    files = ("gis-events.json", "gis-outcomes.csv", "gis-altered.json", SOURCE, "release.json", "asan.json",
             "gis-consumer.csv")
    summary = {
        "helper": FACTORY, "parity_credit": 0, "source_sha256": digest,
        "archive_sha256": sha256(archive.read_bytes()).hexdigest(),
        "result_sha256": {file: sha256((folder / file).read_bytes()).hexdigest() for file in files},
        "factory_calls": 5, "django_passed": 5, "django_altered": {"rounds": 5, "passed": 20, "failed": 5},
        "native": {mode: {"passed": 5, "predicted_failures": 5} for mode in ("release", "asan")},
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def run(archive, folder):
    digest = gis.source_hash()
    parents = consumers()
    folder.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="briar-gis-consumers-") as tmp:
        reference(archive, Path(tmp), folder, parents)
        sites = native(Path(tmp) / "native", folder, parents)
    write_summary(archive, folder, parents, sites, digest)
    print("All five GIS parents passed and detected their changed callback in Django, release and ASan.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path, help="New evidence directory")
    args = parser.parse_args()
    run(args.archive.resolve(), args.reports.resolve())
