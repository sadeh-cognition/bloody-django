# PostgreSQL adapter and Django verification

Briar's optional PostgreSQL adapter shares the core model and query descriptors.
The [Polls server and default application](../README.md) still use SQLite.
See the [database guide](database.md#optional-postgresql-adapter) for execution,
pooling and the supported migration operations.

| Feature | Guide and limits |
| --- | --- |
| DISTINCT ON | [Query implementation](../postgres/pg_distinct.blood) and [seven ordering, projection and join cases](../postgres/pg_distinct_tests.blood). Call `pg_distinct()`, specify the keys with `distinct(fields)`, then order by the same leading fields before calling `values()`. |
| Locking reads | [Transactions, contention and related tables](postgres-locking.md) |
| Server-side cursors | [Chunked reads, projections and transaction lifetimes](postgres-cursors.md) |
| Bulk writes | [Model insert batches](postgres-unnest.md) and [typed column updates, generated UUIDs and timestamps](postgres-typed-writes.md) |
| Extension types | [OID cache, connection callbacks and migration drafts](postgres-type-discovery.md) |
| Backend settings and SQL | [Connections, join coercion, casts and flushing](pg-backend.md) |
| Inspecting a database | [Catalogs, model drafts, sequences and comments](postgres-inspectdb.md) |
| Schema operations | [Extensions, collations and staged checks](postgres-operations.md) |
| Constraints | [Exclusion, checks and uniqueness](pg-constraints.md) |
| Indexes | [Seven access methods, expressions and inspection](postgresql-indexes.md) |
| Concurrent indexes | [B-tree and BRIN changes outside atomic migrations](postgres-indexes.md) |
| Aggregates | [Grouping, statistics, ordering and window functions](pg-aggregates.md) and [subqueries, defaults and grouped filters](postgresql-aggregate-expressions.md) |
| Expressions | [Casts, comparison and math functions](postgres-functions.md) |
| Arrays | [Storage, transforms and lookups](postgres-arrays.md) and [fields, forms and fixtures](postgres-array-forms.md) |
| Range columns | [Bounds, queries and validation](postgres-ranges.md) and [widgets, bindings and fixtures](postgres-range-forms.md) |
| JSON fields | [JSONB projections and predicates](pg-jsonfield.md) |
| hstore | [Storage, queries and fixture conversion](pg-hstore.md) |
| Text search | [Vectors, ranking, snippets and trigrams](postgres-search.md) and [headline annotations](postgres-headline.md) |
| Accent handling | [Bilateral comparisons](postgres-unaccent.md) |

Application databases need their own schema and extension provisioning. Read
the guide for each column type before using the generic schema builder. The
adapter exposes Blood operations for specific behaviors. Existing Python
applications, migrations, annotations and custom fields need separate work.

## Reproduce the results

Use Linux or WSL with the [build dependencies](../README.md#build-and-create-an-application),
Python 3.12, uv, Docker and local `postgres:16` and `postgres:17` images.
For a full rebuild run `bash scripts/verify.sh --postgres`. To rerun just
the adapter against a current core report, run these from the project root.

```sh
python3 postgres/test_pg.py --upstream --version 16
python3 postgres/test_pg.py --upstream --version 17
python3 scripts/postgres_report.py --write
python3 scripts/postgres_report.py --require-complete
```

The last command returns a nonzero exit code while any method remains
unresolved. Omit `--require-complete` to validate the results and see
the totals. See the [combined outstanding list](../compatibility/reports/combined-outstanding.csv)
for each remaining method and its source location.

The [runner](../postgres/test_pg.py) uses a separate disposable loopback
database for each version, checks its server version and replays Django
5.2.20 against it. It also runs the adapter's entire native suite without
cached verdicts, in release mode and under AddressSanitizer. Test-only
extensions and sample data belong to the disposable databases. A run
without `--upstream` gives a developer smoke check only.

## How to read the counts

1. The [core report](porting.md) gives each Django source method one
   baseline classification. The [core outstanding list](../compatibility/reports/outstanding.csv)
   includes every open definition, even when it needs another backend.
2. An adapter case uses `test "postgres app.module.Class.test_method"`.
   The method must already have passed in the PostgreSQL reference inventory
   and have no passing SQLite execution. Every adaptation needs a separate
   test, with inputs and assertions derived from the corresponding source.
3. The [16 report](../compatibility/reports/postgres-ports-16.json) and
   [17 report](../compatibility/reports/postgres-ports-17.json) identify
   the source digest, concrete Python names, defining methods and all
   native test names. Some existing query checks run without a matching
   PostgreSQL-only adaptation. They receive no extra credit.
4. The [combined check](../scripts/postgres_report.py) verifies both
   reports and the core evidence, then counts each covered definition
   once. It rejects a missing native regression, an outdated source hash
   or different method sets between versions.

Neither two passing implementations nor one matching title proves that the
assertions cover the same behavior. The [placeholder review](placeholder-audit.md)
records the earlier coverage corrections. See [coverage](coverage.md)
and [operating limits](operations.md) before relying on any feature.

## Distinct, aggregation and query plans

`PgDistinct.in_bulk` retains ordering within every batch. It requires a unique column or a single matching DISTINCT ON key. Its parameter budget includes existing filters. `PgDistinct.project_key` supports selected lower-case, length, column and subtraction expressions, including a column on a registered related table. Unselected aliases cannot be used as result columns. `pg_expand_json` counts rows after the set-returning projection. Date comparisons bind values separately and the yearly window helper filters in an outer query.

For grouped joins use `PgJoinedCount.compile`. Declare views explicitly using `PgGroupingSource.View`. This includes all projected fields from the view in GROUP BY. The optional assumption of table keys only applies when the relations really are tables with primary keys. The tests execute against both temporary tables and views.

`PgDistinctPlan.explain` accepts typed string pairs for a closed list of PostgreSQL text-plan options. ANALYZE executes the SELECT and can be costly. Use plans generated by the compiler and only enable options supported by your server. GENERIC_PLAN requires PostgreSQL 16 or newer. MEMORY and SERIALIZE require PostgreSQL 17 or newer. `PgLockedRow.refresh` takes an explicit transaction scope and executes the row-lock query before replacing local fields.
