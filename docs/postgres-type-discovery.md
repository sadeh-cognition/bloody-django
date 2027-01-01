# PostgreSQL type discovery and range migration drafts

The [type registry](../postgres/pg_types.blood) is local to your application. One database alias must always represent the same database. The registry assumes a trusted schema search path. Use a new registry after changing servers.

## Connect and refresh

With the target database already bound to `sql.Db`, create a registry and register the current connection.

~~~blood
let types = PgTypeRegistry {}
let current = types.install(.Some("default"))?
let ids = types.get("default",.Hstore)?
for oid in ids.scalar {
    assert current.codec(oid) is .Some(.Hstore)
}
~~~

- `pg_type_oids(name)?` queries the PostgreSQL catalog directly. Its two integer vectors list scalar and array OIDs in corresponding order. Absent types produce empty vectors.
- `get(alias,kind)?` caches catalog results by alias and extension. The supported extensions are `.Hstore` and `.Citext`. Clear the registry cache with `clear()` after installing, removing or replacing an extension. Discard old handler values, then re-register.
- Pass existing aliases to `register_type_handlers` with the corresponding database bound. A maintenance connection uses `.None` and performs no lookup. After installing, forward new application connections to `connection_created(.Some(alias))?`. Uninstalling clears the cache and disables the connection hook and range serializer.
- `codec(oid)` selects the hstore, hstore array or citext array handler. This helper returns metadata. It does not replace the driver's wire decoder or automatically intercept new connections. The adapter's [hstore operations](pg-hstore.md) handle actual values.

## Draft a range field for a Django migration

Call `types.serialize_range(field,default_value)?` after installation. The result describes a Django 5.2 field expression with a psycopg 3 range default and its two module imports. Empty ranges and unbounded endpoints work across field types. Integer and decimal bounds support explicit values. Bounded date and timestamp endpoints require a separate migration. A decimal expression also needs `from decimal import Decimal` in the surrounding file.

The adapter produces text. It never evaluates or applies a migration. Review generated declarations with the project's field definitions and imports.

The [tests](../postgres/pg_types_tests.blood) use extensions in a transaction and check actual driver query counts, OID values, handler installation, removal, cache separation and psycopg 3 expression output.
