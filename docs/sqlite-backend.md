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
