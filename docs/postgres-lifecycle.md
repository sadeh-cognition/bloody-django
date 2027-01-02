# PostgreSQL cursor, warning and command lifecycles

## Share a cursor until the last consumer finishes

For one consumer, prefer [a scoped cursor](postgres-cursors.md). For overlapping consumers, track a transaction-local PostgreSQL iterator using `let owner = plan.tracked(tx)`. Schedule `defer PgCursorOwner.finish(move owner)` immediately. Obtain a consumer with `let handle = owner.iterator()?` and schedule `defer PgIteratorRef.release(move handle)` inside that consumer's scope.

`handle.next(mut owner)?` reads from the shared iterator. `handle.share()` makes another reference to the same position. Releasing a reference only decrements the strong reference count. After the consumer scopes end, `owner.collect()?` issues SQL to close an open portal when no consumer remains. It returns false while references remain or after an earlier successful collection. The final owner cleanup provides a fallback at scope exit. End this scope before ending the transaction.

The [lifetime tests](../postgres/pg_aux_iterator_tests.blood) inspect a live PostgreSQL portal immediately before and after collection. This models the last-reference and collection behavior using Blood ownership and explicit collection. It does not provide a Python cyclic collector.

## Attribute warnings

Call `PgWarningSite.read(path, line)?.capture()` with the checked-out source file and the one-based line number of the operation. The reader accepts a regular UTF-8 source up to 1 MiB and rejects missing and blank lines. Use a fresh capture for each caller. Reading `session.logged_queries(mut capture)` at log capacity emits a user warning. Calling `metric.ordering(orders, mut capture)?` emits the Django 6.1 deprecation warning before checking for conflicting orderings. Prefer `order_by` in new code.

Blood 0.0.26 requires explicit caller metadata. This code cannot inspect the call stack. Callers must maintain line numbers when changing source. The [tests](../postgres/pg_aux_warnings_tests.blood) independently look up the operation in the reported file to catch stale locations. A deployed app without sources can keep using `session.query_log()` and `metric.legacy_ordering()`.

## Launch a terminal client

`PgShell.runshell()` runs psql through the process service on Linux. Use it only from a dedicated terminal process with no other signal manager. The signal disposition is process-wide. The runner temporarily ignores SIGINT during the client invocation and restores the previous action after success or a reported launch failure. Supply trusted command arguments. Keep credentials out of the argument list. The [test](../postgres/pg_aux_shell_tests.blood) isolates the signal changes in a child, inspects the actual disposition inside a launch callback, and verifies restoration without starting psql.

## Check a standalone PostgreSQL application

Expose `pg_check()` from a Blood main providing host services. The arguments `check --settings integration_settings` load the regular file `integration_settings.json` in the current directory. Use a nonempty `SECRET_KEY` and an `INSTALLED_APPS` array containing `"django.contrib.postgres"` or `"briar.postgres"`. A single registration is sufficient. This narrow settings loader supports only the PostgreSQL app and JSON data. It does not import Python settings or discover arbitrary application modules.

The command checks registration without opening a connection. Within a program, use `settings.check(mut registry, models)?` for model-specific checks. Forward future connection events to `registry.connection_created()` and clean up with `registry.uninstall()`. The [tests](../postgres/pg_aux_integration_tests.blood) run the CLI with the locked adapter dependencies offline and separately verify delayed type discovery on a live database. These tests and the SIGINT test require the Blood compiler on PATH.
