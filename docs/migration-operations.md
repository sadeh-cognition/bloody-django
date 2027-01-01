# Executing historical model operations on SQLite

Use `ProjectState.operation` to apply one change from a historical model definition, inspect its SQL or reverse it. These calls are useful for migration tooling and isolated schema work. They do not update a migration ledger. For deployment history and dependency planning, use [named migrations](migrations.md). Use one owner for each table.

## Prepare and execute a change

```blood
let original = briar.ProjectState {}
let book = briar.SchemaChange {
    kind: .CreateModel,
    model: "Book",
    fields: [
        briar.MigrationField {
            field_type: "CharField",
            column: briar.Field { name: "title",kind: .Text,max_length: 120 }
        }
    ]
}
let scope = briar.MigrationScope { database: "default" }
let operation = original.operation("library",book,scope)?
let forward_sql = operation.sql()
let reverse_sql = operation.sql(true)
operation.execute(mut db)?
let current = operation.after.clone()
```

The example creates `library_book` with an automatic integer ID. Pass the successful operation's `after` state to the next call. The original state stays unchanged. Call `operation.execute(mut db,true)?` to reverse that specific operation after undoing its dependents. **Reversal can drop tables and columns.** A recreated column cannot recover discarded values.

For each real change, start outside a transaction on a dedicated connection. Execution checks the stored table definitions, takes an immediate writer transaction, applies the DDL and checks foreign keys before commit. Table rebuilds preserve surviving values, managed indexes and autoincrement sequences. The executor refuses to silently discard triggers or unmanaged indexes, rejects unknown incoming references and restores the connection's foreign key setting. Replaying a SQL preview by hand bypasses these checks.

## Scope and routing

A `MigrationScope` names the connection supplied by the caller. It does not open or select connections. Rules can match a database, app label, model name and a list of typed hints. Every hint in a rule must match. The first matching rule with an explicit `allow` decides. With no decision the operation proceeds.

```blood
let site = briar.MigrationScope {
    database: "reporting",
    routers: [
        briar.MigrationRule { hints: [("seed",.Flag(true))],allow: .Some(true) },
        briar.MigrationRule { database: "reporting",allow: .Some(false) }
    ]
}
let data = briar.MigrationDataOperation {
    app: "library",scope: site,hints: [("seed",.Flag(true))]
}
data.run(mut reporting_db,current,|mut tx: bsqlite.Database,apps: briar.ProjectState| {
    let model = apps.get("library.book") ?? fail bsqlite.Error.NotFound
    model.insert_row(mut tx,[("title",bsqlite.OwnedVal.text("First edition"))])?
})?
```

The reporting table must already exist. Data callbacks run inside a transaction with the historical model registry. `HistoricalModel.insert_row` resolves field aliases and binds values. `run_sql(mut db,current,sql)?` accepts trusted migration SQL, including multiple statements. Leave transaction control and connection settings to the executor. A failed operation rolls back its writes. `data.state_forwards(current)` returns a copy without altering the model definitions.

A swapped model carries `metadata: [("swappable","AUTH_USER_MODEL")]` in its `MigrationOptions`. Supply `settings: [("AUTH_USER_MODEL","accounts.Member")]` in the scope. The historical state retains the original model and its field changes, while SQLite skips the excluded table. A foreign key to an excluded model needs an explicit replacement in the historical definition. For catalog-wide rebinding see [swapping a model](migration-commands.md).

## Supported changes and limits

- Supported types include automatic integer IDs, integer, positive integer, real, text and Boolean fields. A `FloatField` uses SQLite REAL. Mark a custom key with `MigrationField.primary_key`. `db_column` overrides the physical column name.
- Foreign keys default to the referenced primary key. Use a single entry in `to_fields` for another unique field. The operation recomputes referencing columns when a target type, name or text length changes, including when `related_name` is `"+"`. Foreign keys use cascading deletes. A `ForeignObject` with explicit existing local and remote fields is logical metadata only.
- Model creation, deletion, field changes and ordinary indexes are supported. Composite unique and nonunique indexes are tracked independently. Physical column names that stay identical and logical model renames with fixed table names can have empty SQL. Such operations issue no connection queries.
- Integer-to-text conversions are lossless for integer values. Reverse conversion rejects noncanonical strings such as `"007"`. Changing numeric affinity involving real fields, moving tables, inheritance, expression indexes and opaque constraints are outside this API. Exact schema checks may reject externally authored equivalent SQL.
- An operation uses the complete supplied state and routing policy. The operation API does not automatically merge applications' histories, coordinate transactions between databases or import Python code.
