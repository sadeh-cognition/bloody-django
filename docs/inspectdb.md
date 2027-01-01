# SQLite schema inspection

Use `inspectdb_catalog` to read model metadata from an existing SQLite connection. Its `render()` method returns a Django-compatible model draft for review. The convenience function `inspectdb` performs both steps. No application rows are read, and generated code is never executed.

~~~blood
provide { std.sys.Host } {
    let db = open_database(":memory:")?
    defer bsqlite.Database.close(move db)
    let _ = db.exec("CREATE TABLE contact (id INTEGER PRIMARY KEY, label varchar(60) NOT NULL UNIQUE)")?
    let options = InspectDbOptions.parse(["contact"])?
    let catalog = inspectdb_catalog(mut db,options)?
    let contact = catalog.get("contact") ?? fail bsqlite.Error.Usage
    assert contact.primary_key == ["id"]
    assert contact.fields[1].unique
    assert contact.fields[1].max_length == .Some(60)
    std.sys.Stdio.println(catalog.render())
}
~~~

## Selection and output

- With no arguments the main schema is inspected in table name order, excluding SQLite's internal objects. Pass `InspectDbOptions { tables: ["person","invoice"] }` to keep caller order. Set `include_views: true` for views. The argument parser accepts `--include-views` and `--` before positional table names beginning with a dash.
- Optional `table_name_filter` and `normalize_table_name` callbacks receive raw table names. The latter must return a valid ASCII Python class name. An explicit `field_types` mapping such as `[("text","myfields.TextField")]` overrides individual SQL types. Import custom field modules in the reviewed draft.
- Iterate `catalog.entries` for ordered `.Model` and `.Problem` results. A missing table or a table-level introspection failure does not hide other entries. Failure to read the main catalog propagates to the caller.
- Model fields retain the original column, normalized attribute, SQL type, nullability, unique status and relation metadata. The catalog retains implicit integer IDs even when the renderer omits their declaration. Composite primary keys preserve key order and do not become redundant unique groups.
- The renderer sets `managed = False` and uses `models.DO_NOTHING` for relationships. Review model names, delete policies, nullable columns, custom imports and referenced models before using the output. Resolve forward references and non-primary targets against the selected schema.

## Boundaries

This API operates on a caller-supplied connection. It does not install a CLI entry point or modify migrations. Use a connection without temporary objects shadowing names in the main schema and avoid concurrent schema changes. The implementation uses SQLite catalog queries and quoted metadata pragmas. It reads column-level collations and simple JSON validity checks from the stored CREATE TABLE declaration.

SQLite does not preserve every original field type or validation rule. Decimal precision and unknown types are guesses, marked in the output. Defaults, arbitrary check expressions, generated expressions, and full index definitions are outside this renderer. Composite foreign keys and partial unique indexes require manual review. The pinned bsqlite backend cannot create or open a database with a direct functional unique index, so the upstream functional-index method remains pending. Other engines, attached schemas, materialized views and partitions are outside this implementation.
