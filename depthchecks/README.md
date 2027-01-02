# QuerySet companion checks

Run the following command at the repository root with the locked Blood packages installed.

~~~sh
python3 scripts/check_query_depth.py --reports /tmp/briar-query-evidence
~~~

The script copies production sources into a temporary workspace. It runs seven probes against Blood's in-memory SQLite adapter in native release and AddressSanitizer modes. For the membership probe on a live PostgreSQL server, supply one of the following options. Each command needs Docker and the corresponding local image. It starts and removes its own temporary server on loopback.

~~~sh
python3 scripts/check_query_depth.py --postgres 16 --reports /tmp/briar-query-evidence
python3 scripts/check_query_depth.py --postgres 17 --reports /tmp/briar-query-evidence
~~~

Each run must execute every selected probe without cached or skipped verdicts. The final run removes one requested number from the input slice in the temporary copy. Only a failure at the intended count assertion satisfies this negative control.

The raw reports and source hashes go to the requested directory. Use a fresh directory when repeating a backend. The omission report intentionally contains one failed test. Use the script's exit status and the verified summary from that run to interpret it.

| Django 5.2.20 source in queries.tests | What the companion exercises |
| --- | --- |
| ConditionalTests.test_in_list_limit | Bulk-create 2,050 rows and check 1,000, 1,001, 2,000 and 2,050 bound integers. At each size compare ordered values, a missing final member and the excluded complement. |
| ComparisonTests.test_ticket8597 | Treat literal underscore and percent characters correctly in case-insensitive comparisons with wildcard decoys. |
| DefaultValuesInsertTest.test_no_extra_params | Save two instances without user fields and check generated primary keys. |
| DoubleInSubqueryTests.test_double_subquery_in | Project related keys through two nested membership queries with opposite key ordering. |
| EmptyQuerySetTests.test_emptyqueryset_values and test_values_subquery | Order and read an empty projection and filter by empty subqueries against a populated table. |
| WeirdQuerysetSlicingTests.test_empty_sliced_subquery and test_empty_sliced_subquery_exclude | Include and exclude a sliced subquery of length zero with a one-row control. The local food key uses an integer column. |
| NullInExcludeTest.test_double_exclude | Compare rows under a plain predicate and double negation on a nullable name. |

This suite adds no entries to the Django test inventory. The SQLite membership probe also counts placeholders in the PostgreSQL rendering. Only the PostgreSQL commands exercise the live adapter through pg_bulk_create and pg_count. This does not cover Oracle batching.

## SQLite schema transitions

~~~sh
python3 scripts/check_schema_depth.py --reports /tmp/briar-schema-evidence
~~~

Use a fresh output directory. The four checks run in native release and AddressSanitizer modes. They create and inspect an automatic many-to-many intermediary, apply and reverse an added relation while preserving both endpoint rows, inspect and remove an explicit intermediary, and change a foreign key into an integer while preserving existing values. The checks read the SQLite catalog and exercise data constraints. They supplement the SQL rendering review and give no additional Django passes.

## Migration operations

~~~sh
python3 scripts/check_migration_depth.py --reports /tmp/briar-migration-evidence
~~~

This runs 24 release and 24 AddressSanitizer probes against a private copy of the framework. The generated `cases.csv` links them to 34 of 44 screened migration writer examples. The other ten cases use the separate [typed migration writer](../migrationwriter/README.md). Its consumer checks exact source text and imports against the pinned Django fixtures. The report lists each separate comparison by name. `summary.json` binds both reports to their sources. Keep these observations separate from the original named adaptations.
