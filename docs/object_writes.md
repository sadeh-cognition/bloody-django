# Find, create and update SQLite rows

A [queryset](database.md) can resolve a unique object in one transaction. Each result contains `id`, `created` and `row`. The row starts with the integer key followed by the model fields in declaration order. As with `QuerySet.all`, both SQL NULL and empty text appear as an empty string. Use `QuerySet.select` to preserve typed cells.

```blood
let accounts = Model { table: "account", fields: [
    Field { name: "email", kind: .Text, unique: true },
    Field { name: "active", kind: .Boolean, default_value: .Some("1") },
] }
accounts.create(mut db)?
let q = accounts.objects()
let key = [("email", "reader@example.org")]
let first = q.get_or_create(mut db, key)?
assert first.created
let disabled = q.update_or_create(mut db, key, [("active", "0")])?
assert !disabled.created && disabled.id == first.id
```

* `get_or_create(mut db, lookup, defaults)?` returns a matching row unchanged. A missing row is inserted using the lookup fields with the defaults applied over them.
* `update_or_create(mut db, lookup, defaults, create_defaults)?` updates only the fields in `defaults` on a match. For an insert, `.Some(values)` supplies separate creation values and `.None` uses `defaults`. An empty update skips the write.
* Lookup pairs match exactly. `pk` aliases `id`. A name ending in `__exact` is used only for the lookup. Other operators can be applied to the queryset beforehand. Filters already on the queryset restrict the search and never populate an insert. A newly created row can therefore fall outside those filters.
* Use a database unique constraint on the intended identity. Multiple matches raise `MatchError.Multiple`. A collision on another unique column or an existing primary key with different lookup data raises `bsqlite.Error.Constraint`. Slices and distinct queries are rejected. Invalid names, duplicate assignments and attempts to change a matched primary key fail validation.

## Lazy, nullable and typed values

For computed defaults, `manager().resolve` calls a function only when a write is needed. `.Create` supplies creation values and `.Update(row)` receives the previous row. Use `WriteDefaults { values: [("notes", .None)] }` to set SQL NULL on a nullable column.

```blood
let saved = q.manager().resolve(mut db, .UpdateOrCreate, key, |step: ResolveStep| -> WriteDefaults {
    match step {
        .Create => WriteDefaults.new([("active", "1")]),
        .Update(row) => {
            let toggle = if row[2] == "1" { "0" } else { "1" }
            WriteDefaults.new([("active", toggle)])
        }
    }
})?
```

For derived models, `resolve_record<Book>(mut db, .GetOrCreate, lookup, defaults)?` returns `id`, `created`, the raw `row` and a typed `value`. Decoding takes place before the transaction commits. The [guard tests](../framework/db_resolve_guard_tests.blood) cover typed records, missing values, multiple matches and callback errors.

## Related objects

* `book.child_manager(publisher, "publisher_id", publisher_id)?` binds a reverse foreign key for reads and creates. Supplying a different parent through the lookup or defaults fails.
* `books_authors.manager(book_id)?` limits the search to linked authors. A new author and its link are created together. Pass a second list of pairs if the through model needs more values. Use `books_authors.reverse().manager(author_id)?` to work in the other direction. An existing unlinked target with a conflicting unique key produces a constraint error. Use the relation's `add` method to link an existing target.
* `book.objects().manager().with_many("authors", books_authors)?` enables matching a target ID through a subquery. A direct assignment to a many-to-many field during creation is refused. `manager.objects()` returns the scoped queryset.

See the [related manager tests](../framework/db_resolve_related_tests.blood) for complete examples.

## Conditional boolean updates

`q.update_boolean(mut db, "active", .NegatedField("active"))?` flips a boolean database field without reading its previous value into the application. `.Field("other")` copies a boolean. `.When(Q.compare("votes", .Gt, "0"))` evaluates a condition per row, returning false for an unknown SQL condition. `.Unless(condition)` inverts that result. The update respects queryset filters and returns the affected count.

## Transaction behavior and limits

The resolve operations use a SQLite immediate transaction before selecting a row, or a savepoint inside an existing transaction. A competing writer can receive `bsqlite.Error.Busy`. Retry the entire transaction if appropriate, keeping callbacks free of irreversible external effects. An existing outer transaction determines its own locking and final commit. This API has no database routing, row-level locking, automatic model property setters, per-field save hooks, multi-table inheritance or PostgreSQL support.

The [two-connection test](../framework/db_writer_tests.blood) verifies that a competing writer gets a busy error and can find the winning row when it retries after commit. The [resolution tests](../framework/db_resolve_tests.blood) and [update tests](../framework/db_resolve_update_tests.blood) include native ports from Django 5.2.20.

