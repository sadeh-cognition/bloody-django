# Editing SQLite schemas

Use `SchemaTable` to describe a table owned by your application. Keep each version of the description alongside the migration that uses it. `Model.schema_table()` starts with ordinary fields. Pass a list of field names for automatic single-column indexes. Use `SchemaTable { schema: model.constraints(rules) }` for named constraints.

Given an existing `products` model with a text field `name` and an open SQLite connection, the following creates a table, fills existing rows during an alteration, and verifies the new catalog.

```blood
let original = products.schema_table()
original.create(mut db)?
let change = original.edit()
change.add_field(Field { name: "code", kind: .Integer }, .Some("1"))?
change.alter_field("name", Field { name: "label", kind: .Text, max_length: 64 })?
change.collate("label", .Some(.NoCase))?
change.add_index(SchemaIndex.columns("product_pair", ["label", "-code"], true))?
let preview = change.statements()?
change.apply(mut db)?
let current = change.snapshot()?
let catalog = current.verify(mut db)?
```

The optional fill applies once when adding a column or replacing nulls. Use `Field.default_value` for a persistent database default. `alter_field` takes the complete replacement field. A text to integer conversion must round-trip exactly through SQLite's integer representation. Empty strings, overflow, leading zeros and fractional values fail the batch. Rebuilds reject a legacy row whose non-null storage type disagrees with a copied field, including blobs in text fields.

## Indexes and constraints

- `set_indexed` manages a field's automatic index independently of custom indexes. `add_index` and `remove_index` manage named indexes. Prefix a column with `-` for descending order. `deferred_sql()` previews pending index creation.
- `SchemaIndex.lookups` resolves transform paths using registrations on a `DbFunctions` query. `SchemaIndex` also accepts expression terms, a condition and a uniqueness flag. Expression keys use internal virtual generated columns. This enforces uniqueness but does not guarantee SQLite will choose the index for a matching expression in a query.
- Use `add_constraint` and `remove_constraint` for named rules and `add_generated` and `remove_generated` for explicit generated columns. `on_delete` configures cascade, protection or nulling on foreign keys. Nulling requires a nullable field.

Before renaming or removing a field, explicitly remove any dependent custom indexes, constraints and generated columns. Recreate them after the change. This prevents a reused column name from silently inheriting a constraint. Automatic field indexes follow renames. The name `pk` is reserved as an alias of `id`. Adding a physical column named `owner_id` is rejected when an existing expression uses that name as the alias of a foreign key named `owner`.

## Transactions and recovery

`apply_schema(mut db, [SchemaEditor.create(child), SchemaEditor.create(parent)])?` runs multiple plans in order and checks references before commit. `apply_schema_with` accepts a third argument, a callback taking the mutable connection, to prepare data inside the transaction before executing the plans. Keep the callback limited to data operations. Never change connection settings or transaction state in it. The editor refuses to start structural changes if the callback has closed the transaction, but it cannot undo a commit performed by the callback itself.

Simple changes can run inside a savepoint. Rebuilds and deletions require a dedicated connection outside any transaction. The editor temporarily suspends foreign key enforcement there to prevent unintended cascades during replacement, validates relationships before commit and restores the connection setting. This suspension includes the preparation callback, so handle any dependent row updates explicitly there. Even if foreign keys were disabled initially, the final checks still reject orphaned rows. The editor preserves primary keys and autoincrement high water marks. Source verification checks the exact table definition and indexes. Dependent views and triggers may prevent a rebuild, including conservative matches. Leave `__briar_rebuild` and the `__briar_editor_` prefix for internal use. Even a dangling foreign key to the rebuild table prevents replacement.

Call `change.reversed()?.apply(mut db)?` to reverse a supported plan. A reversal can fail if new data violates the original definition. Reversing additions discards the added values, and reversing a fill does not restore prior nulls. Removing source columns or deleting an existing model cannot be automatically undone. Back up data before destructive operations.

This API handles SQLite DDL directly. It does not update the versioned migration ledger or snapshot files. Keep migration state synchronized explicitly and avoid applying older snapshots to edited tables. PostgreSQL execution uses a separate backend.

