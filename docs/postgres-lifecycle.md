# PostgreSQL cursor, warning and command lifecycles

## Share a cursor until the last consumer finishes

For one consumer, prefer [a scoped cursor](postgres-cursors.md). For overlapping consumers, track a transaction-local PostgreSQL iterator using `let owner = plan.tracked(tx)`. Schedule `defer PgCursorOwner.finish(move owner)` immediately. Obtain a consumer with `let handle = owner.iterator()?` and schedule `defer PgIteratorRef.release(move handle)` inside that consumer's scope.

`handle.next(mut owner)?` reads from the shared iterator. `handle.share()` makes another reference to the same position. Releasing a reference only decrements the strong reference count. After the consumer scopes end, `owner.collect()?` issues SQL to close an open portal when no consumer remains. It returns false while references remain or after an earlier successful collection. The final owner cleanup provides a fallback at scope exit. End this scope before ending the transaction.

The [lifetime tests](../postgres/pg_aux_iterator_tests.blood) inspect a live PostgreSQL portal immediately before and after collection. This models the last-reference and collection behavior using Blood ownership and explicit collection. It does not provide a Python cyclic collector.

## Use the legacy driver profile

[PgDriverProfile](../postgres/pg_legacy.blood) exposes the pooling and cursor behavior exercised by the legacy tests. It uses the native Blood PostgreSQL connection. Existing `PgBackend.open` calls keep their current behavior. A connection opened with `PgDriverProfile.Psycopg2.connect` rejects pooling before opening the session and selects the ordinary cursor by default. Parameterized queries continue to use Blood’s native PostgreSQL protocol. Release it with `PgConnection.close`.

`backend.copy_to` quotes a single table identifier. Give `backend.copy_expert` only a fixed, trusted COPY TO STDOUT statement. Both append to `PgCopyBuffer`, whose default limit is 8 MiB across operations. On overflow the adapter drains the response, keeps the previous contents and reports the error. Query logging is optional and may expose SQL text.

The [comparison](../postgres/pg_legacy_tests.blood) checks an empty sessions export, CSV header and query log. Additional tests cover nonempty data and recovery after overflow. For both PostgreSQL 16 and 17 the verifier uses a separate environment with psycopg2-binary 2.9.11 for two Django methods that the default driver skips. It checks the original outcomes against those exact names before updating the report. The resulting evidence is limited to these behaviors.

## Attribute warnings

Call `PgWarningSite.read(path, line)?.capture()` with the checked-out source file and the one-based line number of the operation. The reader accepts a regular UTF-8 source up to 1 MiB and rejects missing and blank lines. Use a fresh capture for each caller. Reading `session.logged_queries(mut capture)` at log capacity emits a user warning. Calling `metric.ordering(orders, mut capture)?` emits the Django 6.1 deprecation warning before checking for conflicting orderings. Prefer `order_by` in new code.

Blood 0.0.26 requires explicit caller metadata. This code cannot inspect the call stack. Callers must maintain line numbers when changing source. The [tests](../postgres/pg_aux_warnings_tests.blood) independently look up the operation in the reported file to catch stale locations. A deployed app without sources can keep using `session.query_log()` and `metric.legacy_ordering()`.

## Launch a terminal client

`PgShell.runshell()` runs psql through the process service on Linux. Use it only from a dedicated terminal process with no other signal manager. The signal disposition is process-wide. The runner temporarily ignores SIGINT during the client invocation and restores the previous action after success or a reported launch failure. Supply trusted command arguments. Keep credentials out of the argument list. The [test](../postgres/pg_aux_shell_tests.blood) isolates the signal changes in a child, inspects the actual disposition inside a launch callback, and verifies restoration without starting psql.

## Check a standalone PostgreSQL application

Expose `pg_check()` from a Blood main providing host services. The arguments `check --settings integration_settings` load the regular file `integration_settings.json` in the current directory. Use a nonempty `SECRET_KEY` and an `INSTALLED_APPS` array containing `"django.contrib.postgres"` or `"briar.postgres"`. A single registration is sufficient. This narrow settings loader supports only the PostgreSQL app and JSON data. It does not import Python settings or discover arbitrary application modules.

The command checks registration without opening a connection. Within a program, use `settings.check(mut registry, models)?` for model-specific checks. Forward future connection events to `registry.connection_created()` and clean up with `registry.uninstall()`. The [tests](../postgres/pg_aux_integration_tests.blood) run the CLI with the locked adapter dependencies offline and separately verify delayed type discovery on a live database. These tests and the SIGINT test require the Blood compiler on PATH.
