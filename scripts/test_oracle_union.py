"""Verify the isolated Oracle diagnostic cannot silently accept an unrelated verdict."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import check_oracle_union as probe


def verdict(mode):
    release = mode == "release"
    engine = "release" if release else "native"
    event = dict(engine=engine, stop="Failed", ran=1, detail="vertices -95.363151 29.763374 -96.801611 32.782057\n")
    event["detail"] += f"blood failure: assert failed in briar:briar.oracle {probe.CASE} (union_tests.blood:20)"
    case = dict(engine=engine, name="briar.oracle " + probe.CASE, cached=False, observation=event)
    return dict(picked=1, executed=1, passed=0, failed=1, cached=0, omitted=0, refused=0, skipped=0, ok=False,
                scope="Reaching", exit_code=1, sanitizer="none" if release else "asan",
                release=release, requested_engine=engine, choices=[case])


class UnionReview(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.output = self.directory / "vertices.txt"

    def test_exact_target_and_uncached_execution(self):
        source = verdict("release")
        for field, value in (("skipped", 1), ("omitted", 1), ("cached", 1), ("failed", 0),
                             ("sanitizer", "asan"), ("scope", "Workspace"), ("executed", 0), ("ok", True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                probe.native_vertices({**source, field: value}, "release", True, self.output)
        for key in ("cached", "name"):
            changed = deepcopy(source)
            changed["choices"][0][key] = True
            with self.assertRaises(ValueError):
                probe.native_vertices(changed, "release", True, self.output)

    def test_communication_error_is_not_an_assertion(self):
        changed = verdict("asan")
        changed["choices"][0]["observation"]["detail"] = "Client failed to connect"
        self.output.write_text("vertices 1 2 3 4")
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

    def test_vertex_count_and_finiteness(self):
        for row in ("", "vertices 1 2 3", "vertices 1 2 nan 3", "vertices 1 2 3 4\nvertices 1 2 3 4"):
            self.output.write_text(row)
            with self.assertRaises(ValueError):
                probe.native_vertices(verdict("asan"), "asan", True, self.output)

    def test_native_success_uses_the_captured_output_file(self):
        data = verdict("asan")
        data.update(ok=True, failed=0, passed=1, exit_code=0)
        data["choices"][0]["observation"].update(stop="Complete", detail="")
        self.output.write_text("vertices -95.363151 29.763374 -96.467222 32.751389")
        self.assertEqual(probe.native_vertices(data, "asan", False, self.output),
                         [[-95.363151, 29.763374], [-96.467222, 32.751389]])

    def test_identical_vertices_can_still_fail_upstream(self):
        reference = dict(method=probe.CASE, expected=[[-95.363151, 29.763374], [-96.467222, 32.751389]],
                         actual=[[-95.363151, 29.763374], [-96.801611, 32.782057]],
                         tolerance=0.00001, equals_exact=False, test_line=908)
        for mode in ("release", "asan"):
            (self.directory / (mode + ".json")).write_text(json.dumps(verdict(mode)))
        (self.directory / "reference.json").write_text(json.dumps(reference))
        failed = ["Django", "release", "asan"]
        probe.summarize(self.directory, "xe", "21.3.0.0.0", failed)
        report = json.loads((self.directory / "union.json").read_bytes())
        self.assertEqual(report["matches_observed_django_vertices"], dict(release=True, asan=True))
        self.assertEqual(report["failed"], failed)
        self.assertEqual(report["parity_credit"], 0)


if __name__ == "__main__":
    unittest.main()
