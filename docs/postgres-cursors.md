# PostgreSQL query iterators

See [shared cursor ownership](postgres-lifecycle.md) for overlapping consumers in the same transaction.

Use [QuerySet.pg_iterator](../postgres/pg_cursor.blood) to read rows in batches on a transaction-bound connection. Build the query first and consume the cursor inside `sql.tx` with the PostgreSQL adapter providing `sql.Db`.

```blood
let query = people.objects()
query.order_by("id",false)
let plan = query.pg_iterator(PgIteratorOptions {
    chunk_size: 128,
    shape: .Flat,
    columns: [.Field("first_name")],
})?
sql.tx(|mut tx: sql.Tx| {
    plan.with_cursor(tx,|mut cursor: PgCursor| {
        while true {
            let item = cursor.next()? ?? break
            let .Flat(name) = item else { fail sql.Error.Decode }
            // Consume this sql.Val before requesting the next row.
            let _ = name
        }
    })?
})?
```

The example assumes an existing `people` model with a `first_name` field. Order explicitly when row order matters. Each call to `with_cursor` creates a fresh iterator. Its first `next()` opens a named `NO SCROLL`, `WITHOUT HOLD` PostgreSQL cursor. It fetches up to `chunk_size` rows at a time, defaulting to 2,000. Exhaustion, explicit `close()`, and leaving the callback release the cursor. Callback errors trigger cleanup while preserving the original error. A failed database statement may require transaction rollback.

Use a short transaction. A cursor holds a connection and can retain a snapshot. Nested iterators use different names on the same connection. When nesting callbacks, put the inner iterator in a helper function as shown in the overlapping cursors test. The pinned Blood compiler can reject two directly nested inline callbacks for aliasing. For small results or drivers that cannot maintain a named portal, set `disable_server_side_cursors: true` to materialize the result at first use.

## Result shapes

* `.Objects` yields an integer key, table name and named `sql.Val` fields. Convert an unannotated object to a matching record with `pg_cursor_record<MyRecord>(object)?`.
* `.Values` yields ordered name and value pairs. `.ValuesList` yields positional values. `.Flat` requires exactly one column. These preserve SQL NULLs.
* The supported expressions are `.Field("column")`, `.Count("column")`, and `.Annotation("alias")` with `count_annotations: [("alias","column")]`. Counts group by the base primary key. This subset does not support joins or arbitrary SQL expressions.

## Binding and verification

Filters always use bound parameters. For `order_coalesce: .Some(("first_name",""))`, the default and explicit `server_side_binding: .Some(false)` render the fallback as an escaped PostgreSQL literal. Don't put secrets in ordering constants. Explicit `.Some(true)` uses parameter slots for these constants. With `distinct()`, separate slots in the SELECT and ORDER BY expressions can cause PostgreSQL to reject the statement, matching the Django 5.2.20 regression. The driver reports this as `sql.Error.Usage`. Prefer the default for this combination. This option concerns coalesced ordering only.

The [tests](../postgres/pg_cursor_tests.blood) inspect PostgreSQL's live `pg_cursors` view. The driver exposes an unnamed portal for the inspection statement, so the tests exclude that exact self-reference. Scope-based cleanup is tested separately from Django's Python garbage collection behavior. Run `python3 postgres/test_pg.py --upstream --version 16` and repeat with version 17.
