# Oracle SQL and schema operations

This optional Blood package is for isolated database comparisons. The database is external to the Polls application. The Oracle integration uses the [connection adapter](../oracle/connection.blood) and the existing [identifier digest](../framework/db_hashes.blood). It is not a general replacement for Django's ORM or a production database service.

## Compile statements and bind values

Given an open `OracleConnection` named `db` and the `OracleApi` service, query a provisioned table with a native plan.

~~~blood
let query = OracleSelect {
    table: "country",
    annotations: [("display_name",.Upper("name"))],
    equals: [("iso_two_letter",.Some("DE"))],
    order_by: ["id"],
    limit: .Some(1),
}
let plan = query.statement()?
let rows = plan.query(db)?
~~~

- [OracleSelect](../oracle/compiler.blood) handles equality predicates, projections, a restricted set of typed expressions, ascending order, slices and locking reads. A nonempty projection list replaces the default star. Call `statement(true)` for a locking query inside a transaction. The caller manages the transaction. A lock with an offset or limit is rejected.
- `oracle_bulk_create(table,columns,rows)?` returns bound INSERT plans for text or NULL values. All rows must have the same supplied columns. The backend's [parameter count calculation](../oracle/operations.blood) expands composite fields and uses 65,535 parameters. The client imposes the lower limit of 128 binds per statement. Large inserts are split accordingly. Execute the batches in a transaction to keep them atomic. Conflict suppression and update-on-conflict are unsupported.
- `oracle_update_all` updates **every row** when executed. The compiler rejects unsupported expressions such as bitwise XOR and SHA224 before calling the driver. NullIf does not accept a NULL literal as its first argument. Explain is unsupported.
- `oracle_identifier` quotes a single name for direct execution. It uppercases names and uses the Django 30-character truncation convention for unquoted names. `oracle_quote_name` also doubles percent signs for percent-format templates. `oracle_table_name` accepts fully quoted owner and table pairs for schema operations. Treat all identifiers and model declarations as trusted metadata. Review collisions after truncation.
- [OracleConnectionOptions](../oracle/policy.blood) guards real pool and connection opening. Set its transaction flags from the calling transaction manager. Its legacy-client setting reproduces the pool configuration error. It does not load a Python driver.

## Inspect or change a disposable schema

- [Catalog methods](../oracle/catalog.blood) use the current user's dictionary views. `db.get_sequences(table,.Some("id"))?` returns primary-key identity metadata. If there is no such identity, it returns the declared auto-field without a sequence name. Omit the auto-field when no fallback is appropriate.
- `db.get_table_description(table)?` gives column names, data types, nullability, identity flags and collation overrides for ordinary tables, views and materialized views. A matching default collation is reported as absent. The view and materialized-view comparisons require the separate extended string profile. The adapter does not provide complete DB-API cursor metadata.
- `db.sql_flush(tables,options)?` reads live foreign key metadata and **returns a script**. The tests inspect this script without running its destructive statements. Review it before use. Truncation discards data, and DDL can commit transactions. Cascade includes dependent tables. Sequence adjustment uses registered sequence descriptors in caller order, or discovered primary-key identities when no descriptors are supplied.
- [Schema helpers](../oracle/schema.blood) support integer, UUID and bounded text fields. Text permits NULL for Oracle empty-string handling. Through tables use integer keys. `OracleThrough.add` checks for existing links before insertion. Concurrent writers can race that check, so retain the database uniqueness constraint and handle insert failures.
- [Fixture import](../oracle/fixtures.blood) reads a single trusted Django XML object using XMLTABLE, an explicit field mapping and an integer primary key. It supports text and integer fields, including nullable foreign key IDs. Reading a NULL text field yields an empty string. Integer NULLs remain absent. XML input is capped at 32,767 bytes and individual text values at 4,000. Do not pass untrusted XML.
- [Test resource setup](../oracle/creation.blood) generates statements for two tablespaces or one test user. The callback receives sensitive SQL for user creation. Do not log it. The caller controls execution. Duplicate resources cancel by default or return `.Reused` when `keepdb` is enabled. No existing resource is dropped or replaced automatically. The three creation tests use the same simulated executor failures and statement capture as Django. They provide no evidence for granting administrative privileges on a live server.

## What to verify

Compare the pinned Django methods with [compiler errors](../oracle/compiler_tests.blood), [naming and field operations](../oracle/operations_tests.blood), [test database setup](../oracle/creation_tests.blood), [pool policy](../oracle/policy_tests.blood), [live catalog reads](../oracle/catalog_tests.blood) and [schema, relationships and XML](../oracle/schema_tests.blood). The four flush cases use distinct tables to avoid collisions between workers. An additional live regression exercises successful bound inserts, batching, projections and updates.

Use an isolated, disposable user and service. Reserve the optional collation cases for a server where Django can cast to VARCHAR2(4001). The cx_Oracle-specific case needs a genuine matching legacy reference run. An unsupported profile, a skipped original or a failed sanitizer run leaves its methods unverified.
