# Offline SQLite snapshots

The optional [snapshot tool](../scripts/snapshot.py) saves one closed SQLite database for the [local Polls demo](operations.md). It uses the Python 3.12 standard library on Linux. No server, worker, scheduler or other database client may be running against the input or destination during any command. The tool cannot detect every open client.

## Save a snapshot

1. Stop all database users. Let SQLite finish recovery, close the database cleanly and complete any WAL checkpoint first. If a journal, WAL or shared memory file remains, preserve the complete database and its sidecars for diagnosis. **Never delete sidecars to make a check pass.** A standalone main file may be missing committed transactions.
2. Use trusted directories on a local Linux filesystem that supports hard links, advisory locks, file permissions and directory sync. Under WSL use the Linux filesystem. The tool also needs `/proc/self/fd`. Choose an unused filename in an existing directory. Reserve space for two copies during save and one during restore or verify. Verify uses the system temporary directory, so choose a trusted `TMPDIR` if needed.
3. Save and retain the reported `sha256` separately in a trusted record. Keep the snapshot private. It may contain session data, user records, password hashes and deleted content. The tool does not encrypt data or authenticate the source of a digest.

```sh
umask 077
mkdir -p "$HOME/briar-backups"
python3 scripts/snapshot.py save ./polls.db "$HOME/briar-backups/polls-01.db"
```

The tool first copies the stopped database into private staging. It checks the SQLite page count against the file length and runs `PRAGMA integrity_check` and `PRAGMA foreign_key_check`. SQLite's backup API produces the destination, which is checked again. A clean, checkpointed WAL-mode input with no sidecars is supported. A saved snapshot uses DELETE journal mode. Its bytes and digest may differ from the original database.

## Verify and restore

Set `digest` to the 64 hexadecimal digits recorded at save time. Use a fresh database path. These commands do not overwrite or migrate the original database.

```sh
digest='replace-with-the-trusted-digest'
python3 scripts/snapshot.py verify "$HOME/briar-backups/polls-01.db" --sha256 "$digest"
python3 scripts/snapshot.py restore "$HOME/briar-backups/polls-01.db" ./polls-recovered.db --sha256 "$digest"
```

Verification and restoration check the supplied SHA-256 before opening the staged copy in SQLite. They repeat the page, integrity and foreign key checks. Restoration publishes a byte-for-byte copy after one more digest check. Each successful command emits one JSON object with `operation`, `sha256`, `size_bytes`, `integrity_check` and `foreign_key_check`. A restore adds `restored_sha256`. Check the exit code before consuming JSON.

Before switching to the recovered file, use the same Polls binary and migration history. Run a private instance against the new path, check `/health/ready/` and compare the expected questions and vote counts. Restoring past account and session state may undo revocations or password changes. Keep the original file offline while validating the result. A successful SQLite check alone cannot establish that the database belongs to this application or has the expected schema. Configuration, uploads and other databases require separate backups.

## Refusals and interruptions

The tool refuses symlink paths, multiply linked inputs, SQLite sidecar names and any existing destination. It rejects `-wal`, `-shm`, `-journal` or `-stmtjrnl` files next to either path, even if they are empty. It allows an inactive regular `.briar-lock` on the source but refuses a lock file beside the proposed destination. Advisory lock checks, repeated metadata checks and sidecar checks are additional safeguards. Exclusive control of the directories and a fully stopped application are still required.

Save and restore stage under the target directory in a private mode-0700 directory. Publication uses a synced mode-0600 file and an atomic no-overwrite hard link. A normal failure before publication cleans staging and leaves no output. An interruption or sync failure after linking can leave a complete file at the requested destination. A forced stop can also leave a private `.briar-snapshot-*` directory. Preserve the files, inspect their state and use a fresh destination before retrying. Do not select an unverified output for service.

Run `python3 -B scripts/test_snapshot.py` for disposable SQLite round trips and failure tests. The tests use no running application or external service.

