"""Exercise snapshot.py against private disposable SQLite files on Linux."""
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import snapshot


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "source.db"
        self.backup = self.root / "saved.db"
        self.new = self.root / "restored.db"
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("""
                PRAGMA application_id = 1234;
                PRAGMA user_version = 7;
                CREATE TABLE question(id INTEGER PRIMARY KEY, title TEXT NOT NULL);
                CREATE UNIQUE INDEX titles ON question(title);
                CREATE TABLE choice(id INTEGER PRIMARY KEY, question_id INTEGER
                    REFERENCES question(id), votes INTEGER, attachment BLOB);
                INSERT INTO question VALUES(7,'Example vote');
                INSERT INTO choice VALUES(13,7,9,X'000102FEFF');
            """)

    def cli(self, *args, success=True):
        result = subprocess.run(
            [sys.executable, "-B", snapshot.__file__, *args],
            text=True, capture_output=True, timeout=10,
        )
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        self.assertNotIn("Example vote", result.stdout + result.stderr)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def assert_clean(self):
        self.assertEqual(list(self.root.glob(".briar-snapshot-*")), [])
        self.assertFalse(self.new.exists())

    def test_round_trip(self):
        first = self.source.read_bytes()
        saved = self.cli("save", self.source, self.backup)
        digest = sha(self.backup)
        self.assertEqual(saved, dict(operation="save", sha256=digest, size_bytes=self.backup.stat().st_size,
                                     integrity_check="ok", foreign_key_check="ok"))
        self.assertEqual(self.source.read_bytes(), first)
        verified = self.cli("verify", self.backup, "--sha256", digest.upper())
        self.assertEqual(verified, dict(saved, operation="verify"))
        self.source.unlink()
        loaded = self.cli("restore", self.backup, self.new, "--sha256", digest)
        self.assertEqual(loaded, dict(saved, operation="restore", restored_sha256=digest))
        self.assertEqual(self.new.read_bytes(), self.backup.read_bytes())
        for path in (self.backup, self.new):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.stat().st_nlink, 1)
        with closing(sqlite3.connect(self.new)) as db:
            self.assertEqual(db.execute("PRAGMA application_id").fetchone(), (1234,))
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (7,))
            self.assertEqual(db.execute("SELECT * FROM choice").fetchall(),
                             [(13, 7, 9, b"\x00\x01\x02\xfe\xff")])
            db.execute("UPDATE choice SET votes=votes+1")
            db.commit()
        self.assertEqual(sha(self.backup), digest)
        self.assertEqual(set(self.root.iterdir()), {self.new, self.backup})

    def test_closed_wal_is_standalone(self):
        with closing(sqlite3.connect(self.source)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            db.execute("UPDATE choice SET votes=22")
            db.commit()
            self.assertIn("sidecar", self.cli("save", self.source, self.backup, success=False))
        before = sha(self.source)
        self.cli("save", self.source, self.backup)
        self.assertEqual(sha(self.source), before)
        with closing(sqlite3.connect(self.backup)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone(), ("delete",))
            self.assertEqual(db.execute("SELECT votes FROM choice").fetchone(), (22,))
        self.assertEqual(set(self.root.iterdir()), {self.source, self.backup})

    def test_foreign_key_violation_rejected_even_with_matching_digest(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DELETE FROM question")
            db.commit()
        self.assert_invalid_database("foreign key")

    def test_index_corruption_rejected_even_with_matching_digest(self):
        with closing(sqlite3.connect(self.source)) as db:
            page = db.execute("SELECT rootpage FROM sqlite_master WHERE name='titles'").fetchone()[0]
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
        data = bytearray(self.source.read_bytes())
        start = data.index(b"Example vote", (page - 1) * page_size)
        data[start] = ord("X")
        self.source.write_bytes(data)
        self.assert_invalid_database("integrity")

    def assert_invalid_database(self, reason):
        digest = sha(self.source)
        for args in (("save", self.source, self.new),
                     ("verify", self.source, "--sha256", digest),
                     ("restore", self.source, self.new, "--sha256", digest)):
            self.assertIn(reason, self.cli(*args, success=False))
            self.assertEqual(sha(self.source), digest)
            self.assert_clean()

    def test_empty_truncated_non_sqlite_and_appended_bytes(self):
        original = self.source.read_bytes()
        for bad in (b"", b"x" * 2048, original[:-1], original + b"trailing junk"):
            self.source.write_bytes(bad)
            self.cli("save", self.source, self.new, success=False)
            self.cli("verify", self.source, "--sha256", sha(self.source), success=False)
            self.assert_clean()

    def test_require_exact_hash_before_sqlite_parse(self):
        self.backup.write_bytes(b"not SQLite")
        for value in (None, "0" * 63, "0" * 65, "z" * 64, "0" * 64):
            option = [] if value is None else ["--sha256", value]
            for args in (("restore", self.backup, self.new), ("verify", self.backup)):
                msg = self.cli(*args, *option, success=False)
                if value == "0" * 64:
                    self.assertIn("SHA-256 mismatch", msg)
            self.assert_clean()

    def test_never_overwrite_existing_files_or_dangling_links(self):
        digest = sha(self.source)
        self.cli("save", self.source, self.source, success=False)
        self.assertEqual(sha(self.source), digest)
        self.new.write_text("KEEP")
        self.cli("restore", self.source, self.new, "--sha256", digest, success=False)
        self.assertEqual(self.new.read_text(), "KEEP")
        self.new.unlink()
        self.new.symlink_to(self.backup)
        self.cli("save", self.source, self.new, success=False)
        self.assertTrue(self.new.is_symlink())
        self.assertFalse(self.backup.exists())

    def test_no_missing_inputs_symlinks_hardlinks_fifos_or_directory_aliases(self):
        self.cli("save", self.backup, self.new, success=False)
        self.assertFalse(self.backup.exists())
        self.backup.symlink_to(self.source)
        self.cli("save", self.backup, self.new, success=False)
        self.backup.unlink()
        os.mkfifo(self.backup)
        self.cli("save", self.backup, self.new, success=False)
        self.backup.unlink()
        self.backup.hardlink_to(self.source)
        self.cli("save", self.source, self.new, success=False)
        self.backup.unlink()
        self.backup.symlink_to(self.root, target_is_directory=True)
        self.cli("save", self.source, self.backup / self.new.name, success=False)
        self.assert_clean()

    def test_input_and_destination_sidecars_are_preserved(self):
        for suffix in ("-wal", "-shm", "-journal", "-stmtjrnl"):
            for name in (self.source, self.new):
                sidecar = Path(str(name) + suffix)
                sidecar.write_bytes(b"KEEP")
                self.cli("save", self.source, self.new, success=False)
                self.cli("restore", self.source, self.new, "--sha256", sha(self.source), success=False)
                self.assertEqual(sidecar.read_bytes(), b"KEEP")
                sidecar.unlink()
                self.assert_clean()
            self.cli("save", self.source, sidecar, success=False)
            self.assertFalse(sidecar.exists())
        Path(str(self.new) + "-wal").symlink_to(self.backup)
        self.cli("save", self.source, self.new, success=False)
        self.assert_clean()

    def test_exclusive_locks_and_closed_demo_lockfile(self):
        lock = Path(str(self.source) + ".briar-lock")
        with lock.open("xb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            self.cli("save", self.source, self.backup, success=False)
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("BEGIN EXCLUSIVE")
            self.cli("save", self.source, self.backup, success=False)
        self.cli("save", self.source, self.backup)
        self.assertTrue(lock.exists())

    def test_source_change_mid_copy_fails_closed(self):
        original = snapshot.copy_input

        def changed(fd, target):
            result = original(fd, target)
            with self.source.open("ab") as out:
                out.write(b"changed")
            return result

        with patch.object(snapshot, "copy_input", changed), self.assertRaises(snapshot.SnapshotError):
            snapshot.run("save", self.source, self.new)
        self.assert_clean()

    def test_creator_racing_final_link_wins(self):
        link = os.link

        def competing_writer(*args, **kwargs):
            self.new.write_bytes(b"other writer")
            link(*args, **kwargs)

        with patch.object(os, "link", competing_writer), self.assertRaises(FileExistsError):
            snapshot.run("save", self.source, self.new)
        self.assertEqual(self.new.read_bytes(), b"other writer")
        self.assertEqual(list(self.root.glob(".briar-snapshot-*")), [])

    def test_sync_failure_leaves_no_partial_file(self):
        with patch.object(os, "fsync", side_effect=OSError()), self.assertRaises(OSError):
            snapshot.run("save", self.source, self.new)
        self.assert_clean()

    def test_literal_names_and_read_only_source(self):
        folder = self.root / "☃ #? read 100%"
        folder.mkdir()
        literal = folder / "file:test?mode=ro#10"
        self.source.rename(literal)
        literal.chmod(0o400)
        before = sha(literal)
        saved = self.cli("save", literal, folder / "copy is 100%.db")
        self.cli("verify", folder / "copy is 100%.db", "--sha256", saved["sha256"])
        self.assertEqual(sha(literal), before)
        self.assertEqual(stat.S_IMODE(literal.stat().st_mode), 0o400)

    def test_private_stage_and_interrupted_copy(self):
        def interrupted(fd, target):
            self.assertEqual(stat.S_IMODE(target.parent.stat().st_mode), 0o700)
            target.write_bytes(os.read(fd, 100))
            raise OSError("Interrupted private write")

        with patch.object(snapshot, "copy_input", interrupted), self.assertRaises(OSError):
            snapshot.run("save", self.source, self.new)
        self.assert_clean()

    def test_sidecar_appearing_during_validation_prevents_publication(self):
        original = snapshot.save_copy
        journal = Path(str(self.new) + "-journal")

        def interference(db, output):
            original(db, output)
            journal.touch()

        with patch.object(snapshot, "save_copy", interference), self.assertRaises(snapshot.SnapshotError):
            snapshot.run("save", self.source, self.new)
        self.assertTrue(journal.exists())
        self.assert_clean()

    def test_final_sync_failure_reports_publication_without_destroying_file(self):
        digest = sha(self.source)
        with patch.object(os, "fsync", side_effect=[None, OSError()]):
            with self.assertRaisesRegex(snapshot.SnapshotError, "was linked"):
                snapshot.run("restore", self.source, self.new, digest)
        self.assertEqual(sha(self.new), digest)
        self.assertEqual(list(self.root.glob(".briar-snapshot-*")), [])

    def test_staged_restore_change_prevented(self):
        publish = snapshot.publish

        def changed(candidate, *args):
            with candidate.open("ab") as out:
                out.write(b"changed")
            return publish(candidate, *args)

        with patch.object(snapshot, "publish", changed), self.assertRaises(snapshot.SnapshotError):
            snapshot.run("restore", self.source, self.new, sha(self.source))
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
