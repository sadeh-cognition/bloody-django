# Historical model state

Use a `ProjectState` to examine model definitions before making database changes. It holds logical model names, fields, indexes and other migration options. A single state can contain models from several applications.

## Compare two migrations

Given consecutive `Migration` snapshots called `first` and `second`, inspect the predicted changes before calling the database migration API.

```blood
let before = ProjectState.from_migration(first,"catalog")?
let operations = second.changes_after(first,"catalog")?
let after = before.project("catalog",operations)?
let expected = ProjectState.from_migration(second,"catalog")?
let matches = after.equivalent(expected)
let sources = after.sources("catalog.publisher")
let fields = after.related_fields("catalog.publisher","catalog.book")
```

`project()` returns an independent snapshot. It validates base classes and field references after the final operation. Forward model references and foreign key cycles are valid. Missing targets and inheritance cycles cause errors. To assemble several apps before validation, use `project(app,steps,false)` on each set of changes, then call `validate()?` explicitly. Calling `apply(app,operation)?` changes the state in place for one operation. An invalid operation leaves that state untouched.

Comparison uses logical names. A different field declaration order alone does not count as a schema change. `snapshot(app)` returns definitions in their current order. A one-time default in a data migration with `preserve_default` disabled is discarded on projection. When a step also installs a different permanent default, inspect the target snapshot and generated SQL as well.

## Find relationships

Use the app label as declared, including any dots or capital letters, and a lower-case model name. For example, `news.Book` is addressed as `news.book`. Unqualified references resolve inside their own app. The reference `self` stays with its declaring model after a rename.

* `ordered_models()?` places declared bases before subclasses and reports missing references.
* `sources(target)` returns the referring models. `related_fields(target,source)` lists their field metadata. Reverse lookup builds an index on first use and retains the relative order of unchanged entries.
* `related_models(key)?` follows relationships in both directions. It includes inherited model dependencies and implicit many-to-many join tables. Set `MigrationField.field_type` to `"ManyToManyField"` for this relationship. Set `through` when a separate model supplies the join.
* `HistoricalModel.get_field("_order")` resolves the configured ordering field, or an ordinary column with that name if present.

This API describes historical relationships. It does not construct Python model classes, run historical managers, rewrite opaque SQL expressions, execute data migrations or guarantee that a backend can perform the change. Use [the database guide](database.md) for executable plans and migration rollback constraints.

## Build a database migration

For a supported logical schema, `state.migration(1)?` produces an initial `Migration`. Use `state.step("catalog",change,2)?` to produce the next snapshot with rename hints for a single operation. These calls do not write to the database. Review both SQL plans, run [model checks](model_checks.md) and make a [backup](snapshots.md) before applying changes.

By default, the table name comprises the app label, an underscore and the lower-case model name. A foreign key column gets the suffix `_id`. Set the final `prefix` argument to false for an existing Briar schema that already has physical table and field names. Use the same naming option throughout the history.

The converter supports the integer ID, integer, text, boolean and foreign key columns, ordinary indexes and groups of unique columns. It rejects unsupported storage types, proxy and inherited models, computed indexes and other options that cannot be preserved. Projecting a logical change can succeed even when a backend cannot execute it. A reversible physical plan requires the normal migration checks.
