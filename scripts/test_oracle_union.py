"""Verify the isolated Oracle diagnostic cannot silently accept an unrelated verdict."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import check_oracle_union as probe


DALLAS = [[-95.363151, 29.763374], [-96.801611, 32.782057]]
REFERENCE_FAILURE = """FAIL: test_unionagg_tolerance (gis_tests.geoapp.tests.GeoQuerySetTest)
  File "/tmp/django-5.2.20/tests/gis_tests/geoapp/tests.py", line 907, in test_unionagg_tolerance
    self.assertIs(
AssertionError: False is not True
Ran 1 test in 7.852s
FAILED (failures=1)
"""


def vertices(points):
    return "vertices " + " ".join(str(value) for point in points for value in point)


def verdict(mode, points=DALLAS, line=34):
    release = mode == "release"
    engine = "release" if release else "native"
    failed = line is not None
    detail = ""
    if failed:
        detail = (vertices(points) + "\n" +
                  f"blood failure: assert failed in briar:briar.oracle {probe.CASE} (union_tests.blood:{line})\n")
    event = dict(engine=engine, stop="Failed" if failed else "Complete", ran=1,
                 detail=detail, budget_reached=False)
    case = dict(engine=engine, name="briar.oracle " + probe.CASE, cached=False, observation=event,
                path="union_tests.blood", reason="Direct", refusal="")
    return dict(picked=1, executed=1, passed=int(not failed), failed=int(failed), cached=0,
                omitted=0, refused=0, skipped=0, ok=not failed, exclusions=[], refusals=[],
                head="a"*64, evaluated="a"*64, listing=False, scope="Reaching", exit_code=int(failed),
                sanitizer="none" if release else "asan", release=release,
                requested_engine=engine, choices=[case])


class UnionReview(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.output = self.directory / "vertices.txt"
        self.output.write_text(vertices(DALLAS))

    def capture(self, points=DALLAS, line=34):
        reference = dict(method=probe.CASE, expected=probe.TARGET, actual=points,
                         tolerance=0.00001, equals_exact=line is None, test_line=908)
        for mode in ("release", "asan"):
            (self.directory / (mode + ".json")).write_text(json.dumps(verdict(mode, points, line)))
            (self.directory / (mode + "-vertices.txt")).write_text(vertices(points))
        (self.directory / "reference.json").write_text(json.dumps(reference))
        (self.directory / "reference.log").write_text(REFERENCE_FAILURE if line else "OK\n")
        rows = "runtime_name,defining_method,python\n"
        if line is None:
            rows += f"{probe.CASE},{probe.CASE},passed\n"
        (self.directory / "reference.csv").write_text(rows)

    def test_exact_target_and_uncached_execution(self):
        source = verdict("release")
        self.assertEqual(probe.native_vertices(source, "release", True, self.output), DALLAS)
        for field, value in (("skipped", 1), ("omitted", 1), ("cached", 1), ("failed", 0),
                             ("sanitizer", "asan"), ("scope", "Workspace"), ("executed", 0), ("ok", True),
                             ("evaluated", "b"*64), ("listing", True), ("refusals", ["refused"])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                probe.native_vertices({**source, field: value}, "release", True, self.output)
        for key in ("cached", "name", "path", "reason", "refusal"):
            changed = deepcopy(source)
            changed["choices"][0][key] = True
            with self.subTest(field=key), self.assertRaises(ValueError):
                probe.native_vertices(changed, "release", True, self.output)
        for key, value in (("ran", 2), ("budget_reached", True), ("engine", "native")):
            changed = deepcopy(source)
            changed["choices"][0]["observation"][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                probe.native_vertices(changed, "release", True, self.output)

    def test_communication_error_is_not_an_assertion(self):
        changed = verdict("asan")
        changed["choices"][0]["observation"]["detail"] = "Client failed to connect"
        with self.assertRaises(ValueError):
            probe.native_vertices(changed, "asan", True, self.output)

    def test_profile_selections(self):
        _, expected = probe.adapter.plan()
        self.assertEqual(expected["reference_servers"], dict(ordinary="xe", legacy="xe", spatial="free"))
        free = expected["spatial"]
        self.assertEqual(len(free["native_tests"]), 5)
        self.assertLess(set(free["native_tests"]), set(expected["native_tests"]))
        self.assertEqual(len(expected["native_tests"]), 55)
        self.assertEqual(free["python_passed"], 4)
        self.assertNotIn(probe.CASE, expected["methods"])
        self.assertNotIn("briar.oracle " + probe.CASE, expected["native_tests"])

    def test_required_capture_and_finiteness(self):
        self.output.unlink()
        with self.assertRaises(ValueError):
            probe.native_vertices(verdict("asan"), "asan", True, self.output)
        for row in ("", "vertices 1 2 3", "vertices 1 2 nan 3", "vertices 1 2 3 4\nvertices 1 2 3 4"):
            self.output.write_text(row)
            with self.assertRaises(ValueError):
                probe.native_vertices(verdict("asan"), "asan", True, self.output)

    def test_wrong_failure_site_and_contradictory_outcomes(self):
        for line in (20, 24, 27, 32, 33, 35, None):
            with self.subTest(line=line), self.assertRaises(ValueError):
                probe.native_vertices(verdict("asan", line=line), "asan", line is not None, self.output)
        self.output.write_text(vertices(probe.TARGET))
        with self.assertRaises(ValueError):
            probe.native_vertices(verdict("release", probe.TARGET), "release", True, self.output)

    def test_conflicting_vertex_captures(self):
        altered = deepcopy(DALLAS)
        altered[1][0] += 0.1
        self.output.write_text(vertices(altered))
        with self.assertRaises(ValueError):
            probe.native_vertices(verdict("release"), "release", True, self.output)

    def test_radial_and_axis_guards_in_vertex_order(self):
        for index, dx, dy, line in ((0, 0.1, 0, 32), (0, 0.000008, 0.000008, 33),
                                     (1, 0, 0.1, 34), (1, 0.000008, 0.000008, 35),
                                     (1, 0.000006, 0.000006, None)):
            points = deepcopy(probe.TARGET)
            points[index][0] += dx
            points[index][1] += dy
            self.output.write_text(vertices(points))
            with self.subTest(index=index, line=line):
                raw = verdict("release", points, line)
                self.assertEqual(probe.native_vertices(raw, "release", line is not None, self.output), points)

    def test_identical_vertices_can_still_fail_upstream(self):
        self.capture()
        failed = ["Django", "release", "asan"]
        probe.summarize(self.directory, "xe", "21.3.0.0.0", failed)
        report = json.loads((self.directory / "union.json").read_bytes())
        self.assertEqual(report["matches_observed_django_vertices"], dict(release=True, asan=True))
        self.assertEqual(report["meets_django_assertion"], dict(Django=False, release=False, asan=False))
        for name in failed:
            first, second = report["ordered_vertex_distances"][name]
            self.assertEqual(first, 0)
            self.assertAlmostEqual(second, 0.33579239054063076)
        self.assertEqual(report["failed"], failed)
        self.assertEqual(report["parity_credit"], 0)

    def test_distinct_vertices_can_both_meet_the_tolerance(self):
        self.capture(probe.TARGET, None)
        altered = deepcopy(probe.TARGET)
        altered[1][0] += 0.000001
        (self.directory / "asan-vertices.txt").write_text(vertices(altered))
        summary = probe.measured_summary(self.directory, "xe", "21.3.0.0.0", [])
        self.assertEqual(summary["matches_observed_django_vertices"], dict(release=True, asan=False))
        self.assertEqual(summary["meets_django_assertion"], dict(Django=True, release=True, asan=True))
        self.assertEqual(summary["parity_credit"], 0)

    def test_reference_failure_requires_the_original_assertion(self):
        self.capture()
        failed = ["Django", "release", "asan"]
        for log in ("Database connection error", REFERENCE_FAILURE.replace("line 907", "line 901"),
                    REFERENCE_FAILURE + "ERROR: teardown\n"):
            (self.directory / "reference.log").write_text(log)
            with self.assertRaises(ValueError):
                probe.measured_summary(self.directory, "xe", "21.3.0.0.0", failed)
        self.capture(probe.TARGET, 34)
        with self.assertRaisesRegex(ValueError, "Django union assertion"):
            probe.measured_summary(self.directory, "xe", "21.3.0.0.0", failed)

    def test_server_and_failure_set_are_bound(self):
        self.capture()
        failed = ["Django", "release", "asan"]
        for version, failures in (("23.26.3.0.0", failed), ("21.3.0.0.0", failed + ["asan"]),
                                  ("21.3.0.0.0", failed + ["unexpected"])):
            with self.assertRaises(ValueError):
                probe.measured_summary(self.directory, "xe", version, failures)


if __name__ == "__main__":
    unittest.main()
