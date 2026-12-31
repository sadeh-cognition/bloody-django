# Collecting dependent rows before deletion

SQLite stores Briar foreign keys with `ON DELETE CASCADE`. Ordinary `Model.delete`, `QuerySet.delete` and `DbInstance.delete` continue to use that behavior. Use a `DeletionCatalog` when the application needs protection, reassignment, deletion previews, per-table counts, or callbacks. All writers that need a policy must use the collector. The catalog does not change the database schema or intercept other SQL.

## Basic use

Assume a contributor can leave while their articles stay visible. The example uses nullable foreign keys and retains their articles.

```blood
let author = Model { table: "author", fields: [
    Field { name: "name", kind: .Text },
] }
let article = Model { table: "article", fields: [
    Field { name: "author_id", kind: .Foreign("author"), nullable: true },
    Field { name: "title", kind: .Text },
] }
let catalog = DeletionCatalog.new([author.clone(), article.clone()], [
    DeleteRule { table: "article", column: "author_id", action: .SetNull },
])?
let q = author.objects()
q.filter("id", .Eq, "42")
let plan = q.deletion(catalog)?
let review = plan.preview(mut db)?
let report = plan.execute(mut db)?
let removed_authors = report.count("author")
```

`preview` lists `objects` and `updates` as proposed operations. Each update contains the affected row key, foreign column and policy. Preview never invokes a default resolver or observer. Execution always recollects under a new transaction or savepoint. Recheck permissions before executing, especially when preview and execution span different requests.

Use `author.deletion(catalog, .Some(42))?.execute(mut db)?` for a known object key. `instance.delete_collected(mut db, catalog)` reapplies the persistent instance scope and clears the instance key only after success. An enclosing transaction may still roll back, in which case discard or reload affected in-memory objects. A queryset with a limit or offset is rejected. Ordering is removed and existing predicates, including subquery filters, remain in effect.

## Policies

Each rule names the **referring** table and column. The default action for every physical foreign key is `.Cascade`.

| Action | Result |
| --- | --- |
| `.Cascade` | Collect matching children and recurse. A row is visited once per table and primary key, including cycles. |
| `.Protect` | Block deletion even when another route would also delete the referencing row. |
| `.Restrict` | Block only references that survive the complete cascade. |
| `.SetNull` | Clear a nullable foreign key on each surviving child. |
| `.Set(id)` | Reassign to a fixed target ID. |
| `.SetDefault` | Use the field's declared numeric default. A nullable field without a default is cleared. |
| `.Resolve(name)` | Request a key from the supplied callback once for this rule if any surviving rows need it. |
| `.Parent` | Mark a required unique FK as an ownership link. Deleting the child also collects the parent unless `plan.keep_parents()` is used. |

An explicit parent link models deletion across related tables. The ORM does not provide automatic Python class inheritance. Keep parent links acyclic. Include intermediate many-to-many tables in the catalog using `relation.through()`. Deleting a participant removes its links, preserving the other participants.

`DeletionError.Protected(message, objects)` and `DeletionError.Restricted(message, objects)` carry the blocking rows as table and ID pairs. `DeletionError.Invalid(message)` covers invalid policies, undeclared dependencies and unsafe substitutions such as a replacement ID included in the same deletion. Handle SQLite failures through `bsqlite.Error`. Instance calls can also raise `InstanceError`. Database operations need `std.sys.Fs`.

## Transactional hooks

Use `execute_with` for late defaults or a transactional audit entry. The following callback assumes a rule of `.Resolve("fallback_author")` and an independent audit table.

```blood
let report = plan.execute_with(mut db, |mut tx: bsqlite.Database, key: str| -> Option<i64> {
    if key != "fallback_author" { fail bsqlite.Error.Usage }
    let fallback = author.objects()
    fallback.filter("name", .Eq, "Editorial staff")
    let row = fallback.first(mut tx)? ?? fail bsqlite.Error.Usage
    let id: Option<i64> = try std.num.parse_i64(row[0])
    .Some(id ?? fail bsqlite.Error.Mismatch)
}, |mut tx: bsqlite.Database, event: DeletionEvent| {
    if event.phase == .After {
        let _ = db_exec(mut tx, "INSERT INTO audit(model, object_id) VALUES (?, ?)",
            [event.object.table.clone(), "${event.object.id}"])?
    }
})?
```

All `.Before` events precede reassignment. `.After` events follow deletion of each table's batch group. Children precede their parents for acyclic dependencies. IDs within a table are ascending before deletion and descending afterward. Cycles can cause SQLite to delete several planned rows at once. Ordering between cyclic tables is unspecified.

Callbacks run inside `db_atomic`. They are trusted application code and must leave the transaction, schema, connection settings and collected graph unchanged. Callback errors roll back the operation. Send external notifications only after the outer transaction commits.

## Generic references and proxies

Register a polymorphic reference using `catalog.generic(GenericDeleteLink { owner: "award", target: "person", tag: "person" })?`. The defaults use `content_type` and `object_id`. Both the tag and the integer object ID must match. A tag can be text or a numeric type ID, according to the column type. Registration is explicit. SQLite cannot discover undeclared polymorphic references.

`model.proxy("Published", Q.compare("published", .Eq, "1"))?` creates a named view with a default filter. A proxy of another proxy adds restrictions. Calls to `objects()` return a scoped queryset over the underlying table. `proxy.reference("owner")` targets that same concrete table. `proxy.create` checks visibility before returning the instance, rolling back if the new row is outside the scope. Catalogs contain physical models once each. Root scope does not limit incoming cascades.

## Integrity and cost

Supply all participating SQLite models, including parent and dependent tables. The collector checks foreign-key enforcement, physical schema compatibility and inbound references before any deletion. It rejects triggers on managed tables. Use an ordinary main-schema connection with no temporary objects shadowing managed names. The supported physical schema uses integer `id` primary keys and standard Briar cascade foreign keys. Custom reference columns, generic foreign-key discovery, `DO_NOTHING`, and PostgreSQL are outside this API.

`report.deleted` counts each deleted row once. `report.counts` is keyed by physical table name and excludes zero counts. `report.updated_fields` counts surviving field assignments. `report.statements` contains SQL templates and bound argument counts for row collection and writes, excluding live catalog introspection, transaction control and application callbacks. Empty ID lists bypass all access. Basic leaf deletes avoid materializing row keys. Other reads and writes are batched, with the collected key set held in memory.

Run `blood test --frozen --engine native db_delete*tests.blood` in the framework package. Direct tests use the Django 5.2.20 `delete` and `delete_regress` suites. Tests labeled `related` exercise the corresponding fast paths with separate data statement counts.
