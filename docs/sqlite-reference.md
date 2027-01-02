# Replaying older SQLite features

Django 5.2.20 skips two JSON error cases if the engine supports JSON. It also skips two database default tests when INSERT supports RETURNING. SQLite 3.34.1 without JSON1 can run all four.

Use [the reference runner](../scripts/sqlite_334.py) only for tests with trusted in-memory data. The build remains in the temporary directory. It must never replace a system library or ship with an application.

On Ubuntu 24.04 with GCC, uv and the system Python 3.12, run the following from the repository root.

```sh
work=$(mktemp -d)
python3 -B scripts/sqlite_334.py --work "$work"
cat "$work/probe.json"
cat "$work/results.csv"
```

For offline use, cache the two dependency wheels in uv, set `UV_OFFLINE=1` and supply the Django archive via `--archive` and SQLite amalgamation ZIP via `--sqlite-archive`. The runner checks the locked Django release and wheel hashes. It checks the ZIP digest, the [published SQLite source digest and version identifier](https://sqlite.org/releaselog/3_34_1.html), and the library loaded by the process. It also verifies the results of direct JSON and RETURNING probes and all four relevant Django backend flags before executing the original methods.

The JSON cases require the original unsupported-function errors from an annotated queryset. The other cases save records using database defaults, reload them, and check a generated integer key, text, date, decimal and a conditional expression. A skip, duplicated execution or mismatched method fails the replay.

## Paired Blood run

Run `python3 -B compatibility/oldsqlite_ports.py` from the repository root to execute both sides against the same compiled library. The [adapter](../oldsqlite/oldsqlite.blood) uses its own in-memory handle and queries real capabilities. This isolates the legacy engine from ordinary framework databases. The [defaults adapter](../oldsqlite/oldsqlite_defaults.blood) supports insert and refresh by row ID. It uses a double constant for the ancillary value of PI because this library has no built-in math function for it. The tested CASE expression runs in SQLite. An additional regression checks selection by key across two rows.
