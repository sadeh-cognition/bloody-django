# PostgreSQL backend helpers

The [backend API](../postgres/pg_backend.blood) covers configuration and
SQL planning. It does not open a database from a Django settings file or
configure connection pooling. Create the pool as described in the
[adapter guide](database.md#optional-postgresql-adapter).

## Database settings

`PgDatabaseTarget.parameters()` produces the database and service portion
of a connection descriptor. Use `.Some("")` for a service-only name and
`.None` for an administrative connection to `postgres`. Names are limited
to 63 UTF-8 bytes. The encoding and template options on `PgDatabaseCreation`
produce a creation suffix. They reject a database creation collation
as Django 5.2 does. These functions never create or drop databases.
Use `pg_server_version()?` to read the connected server's version.
`require_supported()` checks the Django 5.2 minimum version. The verified
matrix currently covers major versions 16 and 17.

## SQL

- `pg_lookup_cast` emits a template for a column expression. For example,
  `icontains` uses `UPPER(%s::text)`. Substitute a checked, quoted column
  for `%s`. Continue binding values separately.
- `pg_prepare_join_on_clause` returns typed column descriptors. When
  physical types differ, it casts the right column to the type of the
  left. Call `sql()` on each descriptor to obtain the SQL for that side.
  The compiler uses the core schema builder's text and bigint mapping.
- `pg_sql_flush` returns a single quoted TRUNCATE statement for a
  nonempty list of table names. It defaults to retaining sequence values
  and excludes CASCADE. Both options are explicit. This function only
  builds SQL. Executing that SQL deletes the data in the selected tables.
  Use only with isolated test data.

The [tests](../postgres/pg_backend_tests.blood) verify generated SQL and
execute joins and sequence reset behavior against temporary tables.
