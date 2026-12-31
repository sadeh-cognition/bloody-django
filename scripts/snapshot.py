"""Save, verify or restore a closed, checkpointed SQLite database on Linux."""
import argparse
from contextlib import ExitStack, closing, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile


SIDECARS = ("-journal", "-wal", "-shm", "-stmtjrnl")
LOCK = ".briar-lock"
DIRECTORY = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
READ_FILE = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW


class SnapshotError(Exception):
    """Only operator-facing explanations, never SQLite data or SQL."""


@contextmanager
def parent_directory(path):
    # Stay attached to the directory we checked, even if an ancestor moves.
    fd = os.open(path.anchor or ".", DIRECTORY)
    try:
        parts = path.parent.parts[1:] if path.anchor else path.parent.parts
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def entry(directory, name):
    try:
        return os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None


def require_clear(directory, name, output=False):
    if output and entry(directory, name) is not None:
        raise SnapshotError("Destination already exists.")
    for suffix in SIDECARS + ((LOCK,) if output else ()):
        if entry(directory, name + suffix) is not None:
            raise SnapshotError("Database sidecar present. Stop all users and resolve it before retrying.")


def identity(info):
    if info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SnapshotError("Expected an existing regular SQLite file with exactly one hard link.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def stopped_input(path):
    """Conservative lock and change detection. Operators must still stop all users."""
    with parent_directory(path) as directory, ExitStack() as stack:
        require_clear(directory, path.name)
        lock_name = path.name + LOCK
        lock = entry(directory, lock_name)
        if lock is not None:
            identity(lock)
            demo_fd = os.open(lock_name, READ_FILE, dir_fd=directory)
            stack.callback(os.close, demo_fd)
            fcntl.flock(demo_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        original = identity(entry(directory, path.name))
        fd = os.open(path.name, READ_FILE, dir_fd=directory)
        stack.callback(os.close, fd)
        fcntl.lockf(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)

        def unchanged():
            require_clear(directory, path.name)
            if identity(os.fstat(fd)) != original or identity(entry(directory, path.name)) != original:
                raise SnapshotError("Database changed during operation.")
            if entry(directory, lock_name) != lock:
                raise SnapshotError("Demo lock file changed during operation.")

        unchanged()
        yield fd, unchanged


def copy_input(fd, target):
    digest = hashlib.sha256()
    with target.open("xb") as out:
        os.fchmod(out.fileno(), 0o600)
        remaining = os.fstat(fd).st_size
        while remaining:
            chunk = os.read(fd, min(remaining, 1024 * 1024))
            if not chunk:
                raise SnapshotError("Input shortened during copy.")
            digest.update(chunk)
            out.write(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


@contextmanager
def checked(path):
    # Only open private, isolated copies through SQLite. Never run recovery on
    # the operator's database or open an unverified backup as a SQLite file.
    size = path.stat().st_size
    if size < 100:
        raise SnapshotError("Missing or incomplete SQLite header.")
    uri = path.as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise SnapshotError("SQLite foreign key support is required.")
        db.execute("PRAGMA query_only = ON")
        db.execute("PRAGMA temp_store = MEMORY")
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        if pages == 0 or pages * page_size != size:
            raise SnapshotError("SQLite page count does not match file size.")
        if db.execute("PRAGMA integrity_check").fetchmany(2) != [("ok",)]:
            raise SnapshotError("SQLite integrity check failed.")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise SnapshotError("SQLite foreign key check failed.")
        yield db


def save_copy(db, output):
    with closing(sqlite3.connect(output, timeout=0)) as dest:
        dest.execute("PRAGMA trusted_schema = OFF")
        db.backup(dest)
        # A cleanly closed WAL database may retain WAL mode in its header.
        if dest.execute("PRAGMA journal_mode = DELETE").fetchone() != ("delete",):
            raise SnapshotError("Could not produce a standalone database.")
    with checked(output):
        pass


def publish(candidate, directory, name, unchanged, expected):
    digest = hashlib.sha256()
    staging = os.open(candidate.parent, DIRECTORY)
    try:
        require_clear(staging, candidate.name)
    finally:
        os.close(staging)
    with candidate.open("rb") as stream:
        fd = stream.fileno()
        os.fchmod(fd, 0o600)
        if stat.S_IMODE(os.fstat(fd).st_mode) != 0o600:
            raise SnapshotError("Private file permissions are unavailable.")
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
        os.fsync(fd)
    if expected is not None and digest.hexdigest() != expected:
        raise SnapshotError("Staged copy changed before publication.")
    unchanged()
    require_clear(directory, name, output=True)
    # link(2) creates one complete file atomically and fails on any existing
    # entry, including a dangling symlink or an intervening creator.
    os.link(candidate, name, dst_dir_fd=directory, follow_symlinks=False)
    try:
        os.fsync(directory)
        candidate.unlink()
        staging = os.open(candidate.parent, DIRECTORY)
        try:
            os.fsync(staging)
        finally:
            os.close(staging)
    except OSError as exc:
        raise SnapshotError("Destination was linked but finalization failed. Inspect it before use.") from exc
    return digest.hexdigest()


def run(action, source, target=None, sha256=None):
    if action not in ("save", "verify", "restore") or (action == "verify") != (target is None):
        raise SnapshotError("Invalid snapshot operation.")
    if action != "save" and not re.fullmatch(r"[a-fA-F0-9]{64}", sha256 or ""):
        raise SnapshotError("Supply the saved 64-digit SHA-256 digest.")
    for path in (source, target):
        if path is not None and (path.name in ("", "..") or path.name.endswith(SIDECARS + (LOCK,))):
            raise SnapshotError("Expected a database filename, not a sidecar.")
    with ExitStack() as stack:
        source_fd, unchanged = stack.enter_context(stopped_input(source))
        root = None
        if target is not None:
            directory = stack.enter_context(parent_directory(target))
            require_clear(directory, target.name, output=True)
            root = f"/proc/self/fd/{directory}"
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=".briar-snapshot-", dir=root)))
        if stat.S_IMODE(work.stat().st_mode) != 0o700:
            raise SnapshotError("Private staging permissions are unavailable.")
        candidate = work / "input.db"
        digest = copy_input(source_fd, candidate)
        unchanged()
        if action != "save" and digest != sha256.lower():
            raise SnapshotError("SHA-256 mismatch.")
        with checked(candidate) as db:
            if action == "save":
                candidate = work / "snapshot.db"
                save_copy(db, candidate)
        size = candidate.stat().st_size
        if target is not None:
            expected = digest if action == "restore" else None
            digest = publish(candidate, directory, target.name, unchanged, expected)
        else:
            unchanged()
        report = {"operation": action, "sha256": digest, "size_bytes": size,
                  "integrity_check": "ok", "foreign_key_check": "ok"}
        if action == "restore":
            report["restored_sha256"] = digest
        return report


def database_path(text):
    if text.rsplit("/", 1)[-1] in ("", ".", ".."):
        raise argparse.ArgumentTypeError("Supply a database filename.")
    return Path(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("save", "verify", "restore"):
        sub = actions.add_parser(action, allow_abbrev=False)
        sub.add_argument("source", type=database_path, metavar="SOURCE" if action == "save" else "BACKUP")
        if action != "verify":
            sub.add_argument("target", type=database_path, metavar="TARGET" if action == "save" else "NEWDB")
        if action != "save":
            sub.add_argument("--sha256", required=True, metavar="HEX")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        report = run(**vars(args))
    except SnapshotError as exc:
        error = str(exc)
    except BlockingIOError:
        error = "Database appears busy. Stop all workers and writers."
    except sqlite3.Error:
        error = "SQLite could not read, validate or copy the database."
    except OSError as exc:
        error = f"Filesystem operation failed ({os.strerror(exc.errno) if exc.errno else 'I/O error'})."
    else:
        print(json.dumps(report, sort_keys=True))
        return 0
    print(json.dumps({"error": error}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
