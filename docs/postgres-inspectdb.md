# Inspecting PostgreSQL schemas

Use [PgInspection](../postgres/pg_inspect.blood) in the optional PostgreSQL adapter with an existing `sql.Db` connection. The read operations query PostgreSQL catalogs for one explicitly named schema. They don't scan application rows, read foreign files, advance sequences, or execute generated source.

## Explore an existing schema

```blood
let inspection = PgInspection {
    schema: "booking",
    include_views: true,
    tables: ["reservation","upcoming"],
}
let tables = inspection.catalog()?
let columns = inspection.describe("reservation")?
let sequences = inspection.sequences("reservation")?
let draft = inspection.render()?
```

* `relations()` lists ordinary and partitioned tables and foreign tables. Enable `include_views` for views and materialized views. Enable `include_partitions` for individual partitions. The optional `tables` list and `table_name_filter` callback restrict the list by raw table name.
* `describe(name)` returns columns in physical order, including native type names, common Django field types, comments, nullability, identity, primary key membership, and single-column foreign key metadata. An empty field type means the mapping needs review. Missing comments are empty strings.
* `sequences(name)` follows serial and identity ownership, including renamed sequences. Both named lookups operate in the selected schema independently of list filters.
* `catalog()` combines relations and columns with unique key information. Included index columns aren't key columns. Querying the entire catalog issues multiple statements. For a stable schema snapshot, use one connection in a transaction with an appropriate isolation level.
* `render()` returns [unmanaged Django model drafts](../postgres/pg_inspect_render.blood) for manual review. It includes the five standard range field types, table and column comments, and markers for views and partitions.

Review generated names, schema search paths, foreign keys, generated expressions, defaults, and composite primary key order before using drafts. Names can collide after normalization. An expression index produces a warning and may leave an incomplete `unique_together` tuple, following Django's inspection convention. Partial uniqueness also requires manual review. Never migrate these inferred constraints automatically. Catalogs and comments can contain sensitive data. Limit access to the metadata and generated text.

## Maintain comments and character columns

[Schema helpers](../postgres/pg_inspect_schema.blood) target the selected schema with validated, quoted identifiers. Use them only from trusted migrations. The list filters above are discovery options, and do not limit DDL privileges.

```blood
let schema = PgInspection { schema: "booking" }
schema.comment_table("reservation",.Some("Room reservations"))?
schema.add_varchar("reservation",PgVarchar {
    name: "source",max_length: 80,
    backfill: .Some("legacy"),comment: .Some("Booking channel"),
})?
schema.resize_varchar("reservation","source",120)?
schema.comment_column("reservation","source",.None)?
```

The backfill applies to existing rows. The migration removes the temporary default before returning. New rows must supply a value unless the field is nullable. Use `resize_varchar` only with an existing varchar column. PostgreSQL validates existing data during the change. DDL can acquire exclusive locks, so schedule it accordingly.

A `PgTableTemplate` supplies shared varchar fields and table comments. Bind it to a name with `template.bind("table_name")`, then call `create(schema)?` on the bound definition. This creates a table with an integer identity primary key and copies the template metadata. It supports the template subset described here.

## Verification

Run the [PostgreSQL suite](postgres-ports.md) with `python3 postgres/test_pg.py --upstream --version 16` and repeat with version 17. The [native inspection tests](../postgres/pg_inspect_tests.blood) use a private schema within a transaction that rolls back after each case. The foreign-table case creates a disposable `file_fdw` definition pointing to `/dev/null` and only inspects its metadata. The tests require the disposable server's DDL privileges. The reader itself requires no extension installation.
