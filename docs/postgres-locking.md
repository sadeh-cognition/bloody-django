# PostgreSQL row locks

Build a locking query on a PostgreSQL queryset. Run it inside a transaction
using the adapter's `sql.pg.Pooled` provider. The example claims one waiting
job. The caller should update its state using the same transaction before
returning. A commit or rollback releases the lock.

```blood
sql.tx(|mut tx: sql.Tx| {
    let source = jobs.objects()
    source.filter("state",.Eq,"waiting")
    source.order_by("id",false)
    source.limit(1)
    let query = source.pg_select_for_update(PgRowLock { skip_locked: true })?
    let plan = query.compile(["id"])?
    let rows = plan.execute(.In(tx.id()))?
    if !rows.is_empty() {
        let id = rows[0][0]
        // Perform the update here with the same transaction handle.
        assert !id.is_empty()
    }
})?
```

`get(tx)` and `one(.In(tx.id()))` require exactly one row. They distinguish
`Missing` from `Multiple`. Compilation is lazy. Execution without an explicit
transaction fails with `PgLockError.Transaction`. The default lock waits.
`nowait` requests an immediate database error on contention. `skip_locked`
omits locked rows. Using both flags is invalid. `no_key` requests the weaker
`FOR NO KEY UPDATE` mode.

The `of` list restricts lock targets. Use `self` for the base row and
`select_related(PgLockJoin { ... })` to declare an inner join, including
the remote column for a reverse one-to-one relationship. The join filters
out rows with missing relations. Use `parent_link` only for tables that
share a primary key. Parent paths can be nested, such as
`country__country_ptr`. The adapter checks the paths when it compiles
the query. The [tests](../postgres/pg_lock_tests.blood) exercise real
contention on independent connections, lock targets and parent paths.

The descriptor API needs explicit relationship metadata. It has no automatic
model inheritance, database router, nullable outer-join lock or proxy model
discovery. String projections follow the adapter's existing conversion
rules, including conversion of SQL NULL to an empty string. Use the typed
database interface when that distinction is significant.
