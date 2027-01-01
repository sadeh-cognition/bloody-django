# SQLite operations and query hooks

Use one `DatabaseWrapper.sqlite(alias)` per open connection. Pass that connection to each query. The caller owns its lifetime. Each wrapper keeps its own callback stack and optional query history. Use the same wrapper for database operations that need the same callbacks.

```blood
priv fn count_statement(mut event: QueryExecution,mut state: Record) -> bool {
    let count = std.num.parse_u64(state.get("count")) ?? 0
    state.set("count","${count+1}")
    true
}

let connection = DatabaseWrapper.sqlite()
connection.execute_wrapper(count_statement,|mut scoped: DatabaseWrapper| {
    let rows = scoped.query(mut db,"SELECT %s",[.Int(17)])?
    assert rows == [["17"]]
})?
assert connection.state.get("count") == "1"
```

Wrap trusted application SQL only. Pass values as bindings. With positional parameters, use `%s` for a value and `%%` for a literal percent sign. Without parameters the query goes to SQLite unchanged. A callback sees all parameter batches, including sensitive values. It can change the SQL or bindings before execution. Returning false ends the chain and bypasses the driver. This interface supports pre-execution callbacks. It does not expose a Python-style continuation or intercept calls on a raw database handle.

Use `connection.atomic(mut db, ...)` to group writes. The outer transaction records BEGIN and the final COMMIT or ROLLBACK when debug logging is enabled. Debug history is bounded by `log_limit` and contains the statement text with placeholders. Avoid sensitive literals. The separate `sqlite_last_executed_query` helper renders actual values for diagnostics and is unsuitable for production logs.

## Schema editing

`model.sqlite_schema_table()` explicitly declares a non-null autoincrement ID. Preserve that choice when constructing later schema snapshots. `model.schema_table()` retains the historical declaration used by existing schema fingerprints.

`sqlite_schema_editor` suspends foreign keys before opening a transaction, checks all references before commit and restores the original setting. A nested call requires that the outer scope already disabled enforcement. Leave transaction control to the framework.

## Resetting disposable test data

`DatabaseOperations.sqlite().sql_flush(...)` only generates statements. The corresponding `execute_sql_flush` deletes data and can reset sequences. Use a dedicated test database, an explicit list of managed tables and a fresh connection. With `allow_cascade` set, reverse foreign keys can bring additional tables into the plan. Inspect it before using the execution method. The method rebuilds the plan inside its transaction.

The temporal scalar helpers in `db_sqlite_truncation.blood` operate on local date and time values. Convert between time zones before truncation. Database operations and catalog readers with no backend configured report unsupported hooks explicitly.

## Test database snapshots

Define a `DatabaseSnapshot` with a `FixtureCodec` and the names of migrated apps. Optional exclusions and the migration router control which models are exported. `serialize_db_to_string` reads the rows in primary key order in a consistent snapshot. For integer-ID models, a `SnapshotManager` uses the base manager scope and can prefetch many-to-many relations in batches of 2,000 owners. Use the plain codec for custom primary keys.

`deserialize_db_from_string` expects trusted fixtures and existing tables. It restores explicit keys, updates existing rows and restores joins. Other rows remain in place. The import checks affected foreign keys before committing. For circular references in a surrounding transaction, enable deferred checks before restoring the rows.

## Cursor results and worker ownership

`BackendCursor.query_typed` preserves SQL nulls and scalar types. In a simple `SELECT text REGEXP pattern` projection, the cursor reads bound operands through SQLite and evaluates the pattern in Blood. This supports literals, parameters and columns, including null operands. The pattern limit is 8 KiB. Compound queries and general `REGEXP` predicates remain unsupported.

`ThreadConnection` checks the native thread on access and close. A `ThreadDatabases` registry holds separate handles for each worker and alias. Protect the registry with `std.sync.Mutex`. The owner grants permission to share a handle. Close shared sessions and release grants before calling `retire` on an exiting worker. This prevents a future worker from inheriting a live session when the OS recycles its ID. Retirement clears the path and makes the storage available to a later worker. The new handle receives a unique ID, so old handles cannot access a replacement. Dispose of the registry after joining all workers. The usual SQLite writer limits apply.

`DatabaseWrapper.sqlite_components` accepts typed factories for database operations, client, names, live feature checks, catalog and field validation. `SchemaEditor.effective_default` preserves a callable returned by a field accessor. `add_with_default` accepts stored scalar fields and rejects unresolved callables.
