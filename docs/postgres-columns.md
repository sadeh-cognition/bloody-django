# PostgreSQL column and index migrations

Use these APIs in the optional PostgreSQL adapter. They expect a trusted migration and an explicit `sql.Db` transaction. Run all steps of one migration under `sql.InTx(tx.id())` with a stable search path. Roll back on any error and discard handles from the failed migration. The editor may acquire exclusive table locks.

## Character fields

```blood
sql.tx(|mut tx: sql.Tx| {
    provide { sql.InTx(tx.id()) } {
        let field = PgCharacterField {
            name: "slug",storage: .Varchar(80),indexed: true,
        }
        let slug = field.create_table("article")?
        assert slug.indexes()?.len() == 2
    }
})?
```

`create_table` creates a table with an implicit bigint identity primary key and one character field. Use `add` for an existing table. Keep the returned handle and call `alter` with the next declaration to change indexing, uniqueness, length, collation or nullability. `indexes()` reads single-key indexes from the PostgreSQL catalog, and `collation()` reads the column's collation.

```blood
let original = PgCharacterField { name: "slug",storage: .Varchar(80),indexed: true }
let slug = original.add("news_entry")?
let changed = slug.field()
changed.unique = true
changed.storage = .Varchar(120)
slug.alter(changed)?
```

A unique B-tree replaces the ordinary index. Character fields with deterministic collations can also receive a pattern-operator index. Nondeterministic collations and arrays omit that index. Set `dimensions` between one and six for arrays, and use `.Varchar(0)` for unbounded varchar. PostgreSQL checks existing values when narrowing a column, including nested array elements. A width-only varchar change uses one schema-qualified ALTER statement. Avoid renaming or replacing tables outside the editor during the migration.

Use `create_one_to_one` on a unique character column to create a referencing table with the same database type and collation. Changing a referencing column independently is unsupported.

## Keys and deferred indexes

```blood
let articles = PgSchemaTable { name: "article" }
let edit = PgTableEditor.new(articles)
edit.add_reference(PgInlineReference {
    column: "author_id",target: PgSchemaTable { name: "author" },nullable: true,
})?
edit.rename("author_id","writer_id")?
edit.flush()?
```

The reference is installed inline. Its constraint is set to immediate in the current transaction so updates can precede index creation. The editor tracks pending key names until `flush`. Use `deferred_sql` to inspect statements. Supply schema and table as separate identifiers for cross-schema references. `PgSchemaTable.alter_serial` changes the integer type of a serial column and its owned sequence, with optional column renaming.

`PgPositiveColumn` separates an application insert default from the database definition. A default-only alteration issues no SQL. A nullable-to-required transition can backfill existing nulls using the supplied default.

## Unique constraints and tablespaces

`PgColumnUnique` supports plain column, upper and lower keys. Optional settings include covering columns, a literal text-prefix condition and PostgreSQL's NULLS DISTINCT behavior. Plain constraint keys may be deferrable. Combining deferral with an index-only option fails validation. Use schema-unique names for deferrable constraints because PostgreSQL's SET CONSTRAINTS targets names within a schema.

```blood
let rule = PgColumnUnique {
    name: "article_code_key",keys: [.Upper("code")],include: ["weight"],
}
let definition = rule.add(model)?
assert definition.references_column(model.table,"weight")
```

Use `columns(model)` to read the installed key and covering columns. An expression occupies a null position. Use `remove(model)` to drop the named declaration. Use `PgIndexPlacement.resolve(model,spec)` to choose a tablespace in descending priority from the explicit index, single field, default index space or model. The adapter does not create tablespaces.

## Reversible operations

`PgCreateStep` and `PgTableComment` can update a cloned `PgMigrationState` before applying DDL. Create steps support an integer identity key, integer, double precision and text fields, optional integer defaults and unique constraints. They expose parameterized inserts through `state.model(app,name)?.insert(...)`. For reversal pass `PgStepOptions { reverse: true }` to `apply`. A comment reversal restores the prior state. A create reversal drops the created table and its data.

This is a typed subset of Django migrations. The adapter does not infer a migration graph, read Python migration files, or reconcile arbitrary existing schema drift.
