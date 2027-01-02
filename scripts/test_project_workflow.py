"""Negative controls for the selected-case evidence and persistent state."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import check_project_workflow as workflow


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_selection(self):
        case = workflow.CASES[0]
        path = self.root / "report.json"
        choice = dict(name=case, path="app/workflow_tests.blood", engine="release", cached=False,
                      observation={"stop": "Complete", "ran": 1})
        data = dict(scope="Reaching", choices=[choice], requested_engine="release", release=True,
                    sanitizer="none", exit_code=0, ok=True, picked=1, passed=1, executed=1,
                    cached=0, failed=0, skipped=0, refused=0, omitted=0, refusals=[], exclusions=[])
        path.write_text(json.dumps(data))
        workflow.validate_report(path, case, "release")
        for change in (
            dict(omitted=1), dict(refused=1), dict(cached=1), dict(executed=0), dict(failed=1),
            dict(skipped=1), dict(scope="Workspace"), dict(choices=[]), dict(choices=[choice]*2),
            dict(choices=[dict(choice, cached=True)]), dict(choices=[dict(choice, name=workflow.CASES[1])]),
            dict(choices=[dict(choice, observation={"stop": "Failed", "ran": 1})]),
            dict(choices=[dict(choice, observation={"stop": "Complete", "ran": 0})]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                path.write_text(json.dumps(data | change))
                workflow.validate_report(path, case, "release")
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            workflow.validate_report(path, case, "asan")

    def test_orphan_and_duplicate_file(self):
        root = self.root / "case"
        workflow.inputs(root)
        (root / "media/notes.txt").write_text("Example")
        (root / "status.txt").write_text("200")
        (root / "catalog.html").write_text("Catalog")
        db = sqlite3.connect(root / "library.sqlite3")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE shelf(id INTEGER PRIMARY KEY, title TEXT);
            CREATE TABLE auth_user(id INTEGER PRIMARY KEY, username TEXT);
            CREATE TABLE entry(shelf_id INTEGER REFERENCES shelf, owner_id INTEGER REFERENCES auth_user,
                               title TEXT, attachment TEXT);
            INSERT INTO shelf VALUES (9, 'Subject');
            INSERT INTO auth_user VALUES (2, 'Reader');
            INSERT INTO entry VALUES (9, 2, 'Title', 'notes.txt');
        """)
        self.assertEqual(len(workflow.observe(root)["records"]), 1)
        extra = root / "media/notes_2.txt"
        extra.write_text("Stale")
        with self.assertRaisesRegex(ValueError, "Unexpected upload files"):
            workflow.observe(root)
        extra.unlink()
        db.execute("DELETE FROM shelf")
        db.commit()
        with self.assertRaisesRegex(ValueError, "Foreign key violation"):
            workflow.observe(root)


if __name__ == "__main__":
    unittest.main()
