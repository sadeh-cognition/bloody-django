# Named SQLite migrations

Use named migrations for new databases with multiple apps that depend on each other. Each app owns a sequence of complete [schema snapshots](database.md). Its version starts at 1. Each later snapshot names the preceding one as a dependency. App names and migration names form the key. Dependencies determine order, even when the input array is unsorted.

## A small catalog

The following code runs inside a function with host capabilities. The [generated project test](../scripts/consumer_tests.blood) exercises the same API through the vendored package.

```blood
let db = briar.open_database(":memory:")?
defer bsqlite.Database.close(move db)
let initial = briar.migration_key("catalog","0001_initial")
let books = briar.migration_key("books","0001_initial")
let category = briar.Model { table: "categories", fields: [
    briar.Field { name: "title", kind: .Text }
] }
let book = briar.Model { table: "books", fields: [
    briar.Field { name: "category", kind: .Foreign("categories") }
] }
let history = [
    briar.NamedMigration {
        key: books.clone(), dependencies: [initial.clone()],
        schema: briar.Migration { version: 1, models: [book] }
    },
    briar.NamedMigration {
        key: initial.clone(),
        schema: briar.Migration { version: 1, models: [category] }
    }
]
let targets = briar.named_graph(history)?.leaf_nodes()
let preview = briar.named_plan(mut db,history,targets)?
assert preview.len() == 2 && preview[0].action.key == initial
let changes = briar.migrate_named(mut db,history,targets)?
assert changes.len() == 2
```

Include the full immutable history on every call. Declare a dependency on each referenced app's required version. Alternatively, `run_before` on a parent adds an edge to a child. A target that has already been applied will undo later changes in its own app and any changes that depend on them. A sibling app that only requires the target can stay in place. To roll an app all the way back, target `briar.migration_key("books","")`. **Rollback can drop tables and columns.** Inspect the plan and back up the database first.

## Replacing a migration chain

To publish a squash, keep its original steps in the catalog. Give the replacement the first step's version, the last step's complete models and indexes, and the dependencies required to create that schema directly. Set `replaces` to the ordered keys of the contiguous same-app chain. The snapshot describes the direct transition from the preceding schema. Omit temporary fields, retired tables and intermediate renames that have no effect on that transition. For example, with two existing initial steps and their final schema, add the following entry to the history.

```blood
let squashed = briar.NamedMigration {
    key: briar.migration_key("catalog","0001_squashed_0002"),
    replaces: [first.key.clone(),second.key.clone()],
    schema: briar.Migration {
        version: 1,
        models: second.schema.models.clone(),
        indexes: second.schema.indexes.clone()
    }
}
```

A fresh database executes the replacement once and records both the originals and the replacement in one transaction. If only the first step was applied, the executor uses the remaining original step. Applying an empty plan also adds a missing marker for a fully applied group. Explicitly targeting an original step reopens the chain, including nested groups. Rolling back a group removes its ledger entries. A successor can retain the original next version during transition.

`named_graph(history)` describes a fresh database. Use `MigrationLoader.from_history(history).load(mut db)?` to inspect the effective graph on a given database, or `named_applied_state(mut db,history)?` to reconstruct the applied models and indexes from the ledger. Neither call changes the database. Keep the original definitions until every deployment has recorded its replacement. Once an original has been retired, the executor cannot roll back to that intermediate schema. Review [prune restrictions](migration-commands.md) before deleting any history.

## Adopting existing tables

`named_plan` and `migrate_named` accept an optional final `MigrationMode`. The default `.Apply` executes the planned SQL. `.FakeInitial` detects tables and columns created by initial steps, including explicit many-to-many intermediary models. Set `initial: .Some(true)` on each step in a split initial migration, or `.Some(false)` to disable detection. `NamedMigration.detect_soft_applied(mut db,history)?` checks for the added objects. Adoption also checks the combined destination with the SQLite snapshot inspector. A plan consisting entirely of initial adoptions allows ASCII case differences in catalog identifiers. Match the physical spelling exactly before executing subsequent schema changes. The inspector does not compare check expressions or trigger bodies.

**`.Fake` changes the ledger without executing or validating the SQL.** Use it only after confirming the physical schema and any required data changes independently. A fake rollback leaves all tables and rows intact. A later real migration checks its starting schema. Each returned `MigrationStep.faked` tells the caller whether SQL was skipped.

## Intentional drops

A missing table or field alone cannot authorize a drop. On a named step, use `retire_models: ["temporary_imports"]` and `retire_fields: [("books","legacy_flag")]` to identify objects removed from the previous snapshot. Each removed column must be nullable or have a database default for rollback. A retirement step cannot include renames. **Rolling back restores the definitions and default values only. Retired data is lost.** Back up the database before applying these operations.

## Checks and boundaries

- `named_plan` reads the ledger without creating it. `migrate_named` recalculates the plan under an immediate writer transaction. By default the schema, data hooks and ledger commit together. See the non-atomic exception below. The executor checks foreign keys after each step and restores the connection's foreign key setting. Start outside a transaction.
- `MigrationRecorder.applied_migrations(mut db)` returns keys in application order. The ledger stores the full serialized definition. An edited or missing applied definition causes a mismatch, except for retired originals covered by a declared replacement. A manually recorded key without a definition cannot be used to fake a completed migration.
- Keep table and index ownership within an app. Both ends of a table rename must belong to consecutive snapshots of that app. Conflicting targets are rejected before DDL. When a migration is needed, the executor checks the current column names against the ledger before modifying tables. Use a single migration system for each set of tables. The Polls CLI continues to use the numbered snapshots and ledger described in the database guide. There is no automatic conversion from a numbered ledger or Django's migration table.
- The standalone graph supports branches, joins, replacement nodes, consistency checks, prefix lookup and iterative forward and backward plans. The SQLite snapshot executor requires a single chain per app and one direction per call. It rejects competing versions. Resolve branch conflicts in the source history before applying it.
- Schema changes follow the numbered snapshot rules with the explicit retirements described above. This API has no arbitrary Python data migrations, automatic squashing, schema drift repair or PostgreSQL execution.

## Inspecting a plan and observing progress

`named_actions(mut db,history,targets)?` returns the ordered keys and directions before SQL generation. Call `plan.execute(mut db,history)?` to apply those actions. A mixed plan fails with `MigrationPlanError.Mixed(message,actions)`. Separate its forward and reverse targets into different calls. Execution recomputes the sequence under a writer lock. If the sequence differs, the executor fails with `bsqlite.Error.Mismatch`. The current catalog supplies the SQL. Keep it immutable, since the preview alone does not pin the definitions of unapplied steps.

Use `migrate_named_with_progress` to observe each step. For example, collect a trace in application-owned memory.

```blood
let events: Vec<briar.MigrationProgress> = []
let applied = briar.migrate_named_with_progress(mut db,history,targets,mut events,
    |mut trace: Vec<briar.MigrationProgress>, move event: briar.MigrationProgress| -> Result<(),bsqlite.Error> {
        trace.push(move event)
        .Ok(())
    })?
```

Rendering emits `RenderStart` and `RenderSuccess`. Apply and unapply events carry the migration key and a flag indicating whether SQL is skipped. The handler runs synchronously inside the transaction. An error from the handler aborts the transaction, including all earlier steps. A step's success event reports completion within the transaction. Wait for the function to return successfully before publishing externally visible changes.

## Data operations and transaction boundaries

Give a named migration an ordered list of `MigrationHook` entries. Supply the handler to `migrate_named_with_data`. The same graph, snapshot planner, history checks and recorder are used for schema and data work. The following example seeds a newly created table and removes the seeded row on reversal.

```blood
let step = briar.NamedMigration {
    key: briar.migration_key("library","0001_initial"),
    schema: briar.Migration { version: 1,models: [
        briar.Model { table: "library_categories",fields: [
            briar.Field { name: "name",kind: .Text,unique: true }
        ] }
    ] },
    hooks: [briar.MigrationHook { name: "seed_v1",when: .Created("library_categories") }]
}
let applied = briar.migrate_named_with_data(mut db,[step.clone()],[step.key.clone()],
    |mut tx: bsqlite.Database, call: briar.MigrationCall| {
        if call.hook.name != "seed_v1" { fail bsqlite.Error.Unsupported }
        if call.backwards {
            let _ = tx.exec("DELETE FROM library_categories WHERE name='Reference'")?
        } else {
            let _ = tx.exec("INSERT INTO library_categories(name) VALUES ('Reference')")?
        }
    })?
```

A hook can run `.Before` all SQL, immediately after a specified table is `.Created(table)`, or `.After` the generated SQL. Describe hooks in execution order. On reversal, the executor mirrors these positions and reverses the order. The example runs the reverse handler before dropping its table. A `.Deferred` hook runs after the other operations in either direction and must succeed before recording the step. The plan exposes hook positions as counts of preceding SQL statements.

The ledger signs callback names, positions and transaction flags. The application owns the code behind each name. Use immutable, versioned names and retain the handlers for reverse migrations. Keep transaction control, connection settings and ledger changes out of the callback. A fake step skips its handlers. Initial adoption skips automatic detection for a migration with handlers. Normal execution without a handler and SQL export both reject live callback steps. Do not combine data hooks with replacement groups or automatic database routing.

**The default transaction covers the entire plan, including callbacks.** Set `NamedMigration.atomic` to `false` only when earlier successful statements must survive a later error. Run that migration as a single step on a dedicated database with exclusive application access and foreign keys enabled. The non-atomic mode supports table and index creation, their reversal and data callbacks. It rejects table rebuilds, column alterations and mixed batches. Set `MigrationHook.atomic` to `true` for a single callback that must roll back on failure, in both directions. The recorder still commits separately after all work succeeds. After a non-atomic failure, inspect and repair partial changes before retrying.

## One-way integer-to-text key changes

A named SQLite migration can convert an existing table's integer `id` and the foreign key columns that reference it to text. Give the step an unchanged snapshot of the owning app. Include dependencies on its previous migration and on the migrations that create each referencing table.

```blood
let change = briar.NamedMigration {
    key: briar.migration_key("author_app","0002_alter_id"),
    dependencies: [authors.key.clone(),books.key.clone()],
    schema: briar.Migration {
        version: 2,models: authors.schema.models.clone(),indexes: authors.schema.indexes.clone()
    },
    text_key: .Some(briar.MigrationTextKey { table: "author_app_author",max_length: 10 })
}
```

The executor rebuilds the parent and the referencing tables in a transaction, casts the old keys to text, recreates declared indexes and preserves autoincrement sequences on referencing tables. The plan fails if a key exceeds the length bound, an unmanaged table references the parent, an affected table has an unexpected definition, or the rebuild would discard external indexes or triggers. Keep foreign key columns free of defaults. This operation cannot be combined with hooks, routing projections, replacement groups or other schema changes in the same step. A later automatic schema change to the converted model or its referencing models is unsupported. Unrelated applications can still migrate.

**Plan the application cutover first.** This is a one-way database operation for applications taking over key generation. Once the key is text, supply IDs explicitly and use parameterized SQL for the affected keys. Briars standard Model and QuerySet helpers still assume integer IDs. Read `named_text_keys(mut db,history)?` alongside the ordinary snapshot to inspect these physical overrides. A real rollback cannot infer integer IDs from arbitrary strings. Restore a backup or perform and verify the reverse conversion independently before changing ledger entries.

## Planning operations

Use `SchemaChange` to review changes within one app before creating a snapshot. For example, an added field followed by a rename can be folded into the model creation.

```blood
let draft = [
    briar.SchemaChange.create(briar.Model { table: "book", fields: [] }),
    briar.SchemaChange.field(.AddField,"book",briar.Field { name: "name", kind: .Text }),
    briar.SchemaChange { kind: .RenameField, model: "book", name: "name", target: "title" }
]
let optimized = briar.optimize_changes(draft,.Some("library"))?
assert optimized.operations.len() == 1
assert optimized.operations[0].fields[0].column.name == "title"
```

The optimizer combines pairs until a pass makes no change. It checks intervening model and field references, including foreign keys and through models. Mark custom SQL, data transforms and other unknown effects as `.Barrier`. Only use `.Elidable` for operations you can discard. The optimizer preserves expressions as metadata. It has no access to live rows, cannot evaluate custom behavior and does not rewrite a migration ledger. Inspect reductions before using them to replace any historical steps.

`suggest_migration_name(operations,initial,now)` uses a supplied UTC timestamp for automatic names. Supply a separate numeric prefix for versioned filenames. `migration_number(name)` reads this prefix or the last numbered suffix of a squashed migration. Check for collisions before writing.

## Detecting and reviewing snapshot differences

Call `next.changes_after(previous,"catalog")?` for a logical comparison of two complete `Migration` snapshots. It uses explicit table and column rename hints and reports index changes, removals and one-time fills. Use `review_after` to also require a plan in both directions. The review does no database I/O.

```blood
let review = next.review_after(previous,"catalog",std.sys.Clock.wall(),.SQLite)?
for sql in review.forward { std.sys.Stdio.println(sql) }
for sql in review.backward { std.sys.Stdio.println(sql) }
```

This returns a suggested name without a version prefix. Use the actual snapshot for execution. A removal may appear in a logical comparison even if the SQL planner rejects it. A successful preview does not guarantee that the current rows satisfy new constraints.

For comparisons of richer model definitions, pass two lists of `.CreateModel` records to `detect_changes(before,after,Detection { app: "catalog" })?`. Include the complete state of a single app. The detector compares field definitions, model options, managers, table comments, column groups, indexes and constraints. Use canonical strings for extra metadata such as field attributes and expression definitions. The detector treats those values as opaque. The `rename_fields` and `rename_models` switches opt into structural matching. If there are multiple candidates, supply explicit `columns` or `tables` instead. Review every proposed rename.

Django's multi-app dependency splitting, Python model discovery, proxy conversions, interactive questions and custom field deconstruction are outside this API. Logical changes can describe more operations than the SQLite or PostgreSQL executors can apply.
