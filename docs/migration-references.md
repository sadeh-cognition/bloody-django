# Deferred schema references

`DdlStatement` keeps identifiers separate until a statement is rendered. A rename updates every matching part. The table qualifier and referenced column change together, including the target side of a foreign key. Bindings for expressions with `qualify: false` track the same names without printing a table prefix.

```blood
let table = DdlReference { kind: .Table, table: "person" }
let fields = DdlReference { kind: .Columns, table: "person",
    columns: [DdlColumn { name: "surname", descending: true }] }
let statement = DdlStatement {
    template: "CREATE INDEX people_order ON %(table)s (%(fields)s)",
    parts: [("table",table),("fields",fields)]
}
statement.rename_table("person","people")
statement.rename_column("people","surname","family_name")
let sql = statement.render()
```

Use trusted schema templates and callbacks. Identifiers are double-quoted by default. `.Literal` parts are raw SQL supplied by the application. `.IndexName` and `.ForeignKeyName` produce names for the schema editor to quote. This renderer handles column references, ascending and descending order, and single-column upper, lower and length expressions. The pinned bsqlite backend supports plain column indexes and expression reads. It rejects expression indexes, even when their SQL renders correctly. This limitation remains open.
