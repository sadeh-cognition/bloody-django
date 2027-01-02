# Running application tests with private databases

Use `SuiteRunner.setup_databases()` to prepare SQLite storage for a run. It groups aliases by test database signature, puts `default` first in its group, orders dependencies and configures mirrors before it takes any snapshots. A cycle between two aliases of one database is an error. For planning alone, use `ConnectionHandler.get_unique_databases_and_mirrors()` or `dependency_ordered()` for an already grouped list.

```blood
test "a test can use its own SQLite database" {
    provide { std.sys.Host } {
        let connections = ConnectionHandler.new([
            ("default",DatabaseEntry { engine: "django.db.backends.sqlite3" }),
        ])
        let runner = SuiteRunner { verbosity: 0 }
        let run = runner.setup_databases(connections)?
        defer RunnerDatabases.close(move run)
        run.using("default",|mut db: bsqlite.Database| {
            let _ = db.exec("CREATE TABLE example (id INTEGER PRIMARY KEY)")?
            assert table_names(mut db)?.contains("example")
        })?
    }
}
```

All SQLite paths belong to a private temporary directory. The configured database name and test name determine grouping only. In particular, `:memory:` selects separate database identities per alias, backed here by private files so that subsequent callbacks can reopen a connection. Mirrors and explicit aliases share a file. The dummy backend accepts setup and teardown but rejects queries. Other engines are unsupported by this runner.

For each group, supply at most one `RunnerDatabaseFixture` to `RunnerDatabaseOptions.fixtures`, using its first alias. List model schemas in creation order. Supply a `DatabaseSnapshot` with its trusted codec and migrated apps, and optionally pass serialized initial data. This is explicit schema setup. Applications remain responsible for any additional migrations. Select which canonical aliases to capture with `serialized_aliases`. Retrieve a snapshot with `run.serialized(alias)`.

Between transactional cases, call `run.flush_case(alias, models)` to delete rows from those tables and referencing tables. Then call `run.prepare_case(alias, models, RunnerCaseOptions { reset_sequences: true, serialized_rollback: true })` to reset the relevant sequences and restore captured rows. Both options default to false. Restoring requires a snapshot. Failure rolls back the preparation transaction. Since flushing is a separate step, the caller should abort the run if restoration fails.

To inspect the final database settings and recorded operations, consume the run with `runner.teardown_databases(move run)` instead of scheduling `RunnerDatabases.close`. With `keepdb: true`, the report includes a retained directory to clean up manually. Its contents can include sensitive test data. Subsequent runs always create a new directory.

## Worker execution

`SuiteRunner.run_parallel()` uses the Blood task provider, a clock, and a shareable implementation of `RunnerWorkerCatalog`. The catalog resolves trusted callbacks locally by case ID. The built-in scheduler partitions whole case classes over at most 64 logical workers, runs workers in pairs and replays the events in discovery order. The `spawn` and `fork` settings describe initialization conventions. No operating-system process is created. There is no automatic database cloning per worker. Use independent worker databases for mutation or run those cases serially.

For a custom scheduler use `SuiteRunner.run_with_pool()`. On the parallel path it initializes the suite, calls the configured initialization hook, then invokes the launcher. With `spawn`, the runner passes connection settings and only the requested serialized snapshots. The optional process setup callback runs in the coordinator once per logical worker. Only provide trusted configuration and disposable test database settings.

Case metadata, exception data and remote results use typed JSON. A packet is limited to 4 MiB and a result can include at most 100,000 events. Local callbacks stay in the application. A case that cannot be matched to exactly one registered executable is rejected. Custom exception adapters should be registered consistently at both ends. This supports data round trips and constructor validation without Python pickle interoperability.

`SuiteRunner.discover()` accepts host callbacks for checking and installing a process fault handler. It respects `--no-faulthandler`, preserves an existing handler and falls back to the original standard error descriptor if output is captured. Signal installation belongs to the host. Constructing a plain `SuiteRunner` never installs a process signal handler.

## Check the runner tests

Run the [negative controls](../scripts/runner_controls.py) on Linux with Python 3.11 or later and the pinned Blood toolchain. Choose a new output directory.

~~~sh
work=$(mktemp -d)
python3 scripts/runner_controls.py framework "$work/results"
cat "$work/results/status.csv"
~~~

The script checks the runner source digests and runs 23 native tests in a private copy. It makes four temporary changes, one at a time.

| Change to the runner | Expected failing assertions |
| --- | --- |
| Leave the test database name in place when retaining a database | The original connection name must be restored. |
| Invert the sequence reset flag | Each of two tests must receive primary key 1 after resetting the SQLite sequences. |
| Serialize a local callback as an empty attribute | The worker packet must omit the attribute. |
| Reinstall an active process fault handler | The installer must receive no call. |

A control passes only if the expected tests fail at the specified assertion lines. Crashes, timeouts, missing tests, cached verdicts, skips, refusals and other failures invalidate the check. The script restores the source between changes and runs the unchanged suite again. It records source and compiler information, patches, a CSV summary and native JSON reports. Local failure details can contain temporary paths. Review the expected assertions and source digests together after changing the implementation.

These controls check five existing Django adaptations. They add no new method coverage.
