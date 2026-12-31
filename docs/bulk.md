# Batched SQLite writes

Use `Model.bulk_create` for inserts and upserts. Use `Model.bulk_update` for updates by primary key, or `QuerySet.bulk_update` to apply additional filters. Both APIs take a slice and fail with `BulkError` for argument errors or `bsqlite.Error` for conversion, SQL and constraint errors.

The example assumes an open SQLite connection from [the database guide](database.md). It updates a saved row using its current database value.

```blood
let stock = Model { table: "stock", fields: [
    Field { name: "code", kind: .Text, unique: true },
    Field { name: "available", kind: .Integer, default_value: .Some("0") },
] }
stock.create(mut db)?
let incoming = [
    BulkRow.new([("code", "A"), ("available", "4")]),
    BulkRow.new([("code", "B"), ("available", "8")]),
]
let options = BulkOptions {
    update_conflicts: true, unique_fields: ["code"], update_fields: ["available"],
}
let saved = stock.bulk_create(mut db, incoming, options)?
let decrement = F.field("available").calc(.Subtract, F.number(1))
let edits = [
    BulkRow { id: saved.ids[0], values: [("available", .Expression(decrement))] },
    BulkRow.new([("available", "6")], saved.ids[1]),
]
let eligible = stock.objects()
eligible.filter("available", .Gt, "0")
let result = eligible.bulk_update(mut db, edits, ["available"], 100)?
assert result.affected == 2 && result.statements == 1
```

For derived records, call `bulk_create_records<Book>(mut db, books, options)?` or `bulk_update_records<Book>(mut db, changes, ["published"], 100)?`. Pass a slice of records for creation and a slice of `(i64, Book)` pairs for updates. The [typed record regression](../framework/db_bulk_defaults_tests.blood) shows field selection.

## Values and identity

* `BulkRow.new` takes named text values and an optional integer primary key. Names are checked against the schema, and values use the same typed SQL bindings as ordinary model writes. Set `BulkRow.id` for an explicit ID, including zero.
* Use `BulkValue.Null` to clear a nullable column. Omitting the column on insert lets the database supply its default. `BulkValue.Related(.Some(parent_id))` binds an existing foreign key. `.Related(.None)` identifies an unsaved parent and raises an error when that field is written. Supply the saved key explicitly after saving the parent.
* `.Expression` accepts the existing `F` operations. Insert expressions may use constants and functions. Column references are available on update. `.Now` uses SQLite `CURRENT_TIMESTAMP` on a text field. For a long-lived connection refresh SQL time with `db.set_clock_wall_ns(std.sys.Clock.wall().ns)` before the write.
* Creation returns `BulkResult.ids` in input order. Explicit primary keys are inserted first. New IDs come from SQLite `RETURNING`. Upserts match IDs using the conflict columns. If a target value comes from a default, SQL NULL or an expression, that row uses its own statement. Generated ID ordering assumes the framework's ordinary SQLite `AUTOINCREMENT` table. The input objects remain unchanged.
* `BulkOptions { ignore_conflicts: true }` skips unique and primary key collisions. Generated IDs stay `.None` even for successful inserts in this mode. Explicit IDs echo the caller's value and do not prove that the row was inserted. Check `affected`. Other constraint violations still fail.
* `update_conflicts` requires `unique_fields` matching a primary key or unique constraint, and a nonempty `update_fields` list. `"pk"` aliases `"id"` in the conflict target. Only named update fields are replaced with their proposed values, including defaults for omitted columns. Updating primary keys or combining the two conflict modes fails.

## Batches and transactions

A call runs atomically, using a savepoint inside an existing transaction. A later constraint failure rolls back the complete call. `BulkResult.statements` counts executed data-changing statements, excluding transaction control. `affected` counts inserted or matched rows across those statements. Updates leave `ids` empty.

Pass a positive `batch_size`. Each statement uses at most 500 rows and 999 bound parameters, including filters and expression literals. Different insert column sets also split a batch. All rows are prepared in memory before execution. For large inputs, submit smaller slices inside `db_atomic` if all slices must commit together.

Updates require an ID and every selected field. A missing database row or a row excluded by the query contributes zero. The first occurrence of a repeated ID wins within one SQL `CASE` statement. A later batch can update it again and count it again. Sliced and distinct querysets are rejected.

These APIs cover SQLite models with a single framework-managed integer key. They do not implement database routing, model inheritance, implicit object-state mutation, per-instance save hooks, or PostgreSQL bulk upserts. The older `Model.bulk_insert` remains available. See [creation](../framework/db_bulk_create_tests.blood), [upsert](../framework/db_bulk_upsert_tests.blood), [update](../framework/db_bulk_update_tests.blood), and [default and relationship](../framework/db_bulk_defaults_tests.blood) tests. Names prefixed `related` indicate partial adaptations, including explicit parent-ID assignment, text date and decimal storage, and single-connection rollback.

