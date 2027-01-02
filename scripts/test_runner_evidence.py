"""Check the offline runner evidence gate without invoking Blood or Django."""
import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import check_runner_evidence as check


class EvidenceTests(unittest.TestCase):
    def edit_record(self, name, key, value):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for original in ("runner-fixtures.csv", "nested-runner.csv", "helper-observations.csv"):
                (folder / original).write_bytes((check.AUDITS / original).read_bytes())
            path = folder / name
            rows = check.records(path)
            rows[0][key] = value
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
            with patch.object(check, "AUDITS", folder), self.assertRaises(ValueError):
                check.verify()

    def test_committed_inputs_regenerate(self):
        check.verify()

    def test_changed_runner_source(self):
        original = check.normalized

        def changed(path):
            data = original(path)
            return data + b"\n// changed\n" if path.name == "runner_events.blood" else data

        with patch.object(check, "normalized", changed), self.assertRaisesRegex(ValueError, "evidence changed"):
            check.verify()

    def test_fixture_link_cannot_claim_an_unrelated_assertion(self):
        self.edit_record("runner-fixtures.csv", "failed_assertion_when_removed", "1")
        self.edit_record("runner-fixtures.csv", "control_parent", "other.test")

    def test_changed_mutation_and_observation(self):
        self.edit_record("nested-runner.csv", "native_after", "999")
        self.edit_record("nested-runner.csv", "mutation", "Unverified alternative")

    def test_one_run_cannot_refresh_the_manifest(self):
        with self.assertRaisesRegex(ValueError, "both report"):
            check.verify(Path("fixture-only"))
        with self.assertRaisesRegex(ValueError, "both report"):
            check.verify(export=Path("not-written.csv"))


if __name__ == "__main__":
    unittest.main()
