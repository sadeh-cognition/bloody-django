"""Verify the expected-failure evidence without adding a passing test label."""
import csv
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import expected_failures as replay


class ExpectedFailures(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((replay.SOURCE / "expected-failures.json").read_bytes())

    def test_inventory(self):
        with (ROOT / "compatibility/audits/remaining-review.csv").open() as stream:
            reviewed = list(csv.DictReader(stream))
        names = {row["method"] for row in reviewed if row["classification"] == "expected failure"}
        self.assertEqual(names, replay.COMMON | replay.ARRAYS)
        self.assertEqual(len(names), 7)
        self.assertEqual(self.data["parity_credit"], 0)
        self.assertEqual(self.data["django"], "5.2.20")
        self.assertEqual(self.data["modes"], ["release", "asan"])
        self.assertEqual(self.data["source_sha256"], replay.digest())
        self.assertEqual(set(self.data["observations"]), {"sqlite", "postgres16", "postgres17"})

    def test_profiles(self):
        for profile, result in self.data["observations"].items():
            refs = result["expected_failures"]
            native = replay.COMMON if profile == "sqlite" else replay.ARRAYS
            self.assertEqual(set(refs), native | replay.COMMON)
            self.assertEqual(result["native_tests"], sorted("briar.diagnostic " + n for n in native))
            for name, signature in refs.items():
                with self.subTest(profile=profile, name=name):
                    event = dict(signature, source=name, frames=[name.rsplit(".", 1)[1]])
                    self.assertEqual(replay.validate_errors([event]), {name: signature})
                    for key, wrong in (("frames", []), ("exception", "builtins.RuntimeError"),
                                       ("detail", "unrelated failure"), ("sqlstate", "08000")):
                        invalid = event.copy()
                        invalid[key] = wrong
                        with self.assertRaises(ValueError):
                            replay.validate_errors([invalid])


if __name__ == "__main__":
    unittest.main()
