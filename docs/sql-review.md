# ORM review for the 817 SQL tests

[The baseline](../compatibility/audits/sql-fbf0b09.csv) freezes the 817 direct SQL cases
from fbf0b09 across 47 areas. It records the original Blood location and body digest.
[The SQLite replay](../compatibility/audits/sql-reference.csv) covers exactly those
817 methods from the locked Django 5.2.20 archive. The replay verifies both runtime
and defining identities and requires one entry into each original body and a pass.

The observer counts SQLite cursor calls and selected Django database methods
while the original test body executes, including helpers it calls. It excludes
fixture setup and teardown outside the body. Raw events include internal
operations. The CSV omits the low-level query and join planner and common
property accesses. Cursor calls count executions of Django's wrapper methods,
including one call per executemany batch. They do not measure affected rows.

61 original bodies made no observed cursor calls. For example, some test
query construction or an error before execution. In test_in_list_limit the
backend's parameter guard bypasses the assertions on SQLite. Both
[PostgreSQL 16](../compatibility/audits/sql-membership-16.csv) and
[PostgreSQL 17](../compatibility/audits/sql-membership-17.csv) ran the original
bulk create and all four membership counts with 1,000, 1,001, 2,000 and
2,050 values. Profiling confirms which paths Django takes. It cannot certify
an equivalent Blood implementation.

## Reproduce the original tests

Use a fresh output directory for each command. The two PostgreSQL commands
need Docker with the corresponding local server image.

~~~sh
uv run --project compatibility --locked python -B scripts/replay_sql_reference.py --archive "$DJANGO_ARCHIVE" --reports /tmp/sql-sqlite
for version in 16 17
do
  uv run --project compatibility --locked --extra postgres python -B scripts/replay_sql_reference.py --archive "$DJANGO_ARCHIVE" --membership-postgres "$version" --reports "/tmp/sql-pg-$version"
done
~~~

Compare the original fixture, operations, results, errors and side effects
before retiring a direct SQL check. Keep SQL for assertions about SQL and
for independent fixture setup. A check that supplies the answer as a SELECT
cannot demonstrate that the ORM can construct that query. Review the
[separate depth screen](test-depth.md) and [release requirements](operations.md)
alongside this evidence.

## Framework replacements

The [replacement ledger](../compatibility/audits/sql-replacements.csv) records the current Blood sources. The count tracks
changes in the screen. It does not award new pass credit. Combined and
deployment reports for fbf0b09 are historical until rerun.

[Join promotion](../framework/sql_joins_tests.blood) covers 11 disjunction,
eight nullable relation and two projection cases. Each test constructs the
Django condition in Blood. Assertions inspect generated joins, selected
rows or both, according to the original. The natural-key fixtures deliberately
separate unique values from primary keys. FilteredQuery.join_to() registers
a query mapping, leaving enforcement of schema constraints to the caller.

The 21 replacements and 59 existing filtered-relation tests passed on
Linux SQLite in fresh native release and AddressSanitizer runs. In a separate
private release build, replacing the call to fr_required(q) with an empty
list made 15 of the 21 replacements fail assertions. The other six also
check behavior where an outer join is correct.

[Selections and values](../framework/sql_values_tests.blood) replaces 14 more
checks. Running these tests against the previous implementation reproduced
three failures. Excluding a subquery lost a NULL in the outer table. Two
empty slices still contacted SQLite. The zero-length tests now also run
against an uncreated table, where executing a SELECT would fail. All 14
and 66 existing query tests passed in fresh release and ASan runs.

Run `python3 scripts/check_sql_ports.py` to reconcile the 817 originals
with current sources. The script rejects altered sources outside the
replacement suites, repeated bodies, missing assertions and changes to
the baseline. It cannot determine semantic equivalence. After inspecting
new ports, update both the depth screen and this ledger with `--write`.
For a fresh Linux run of only the named replacements, specify a new
directory with `--reports /tmp/briar-sql-runs`. This compiles the full
library and the replacement suites, verifies each name, path and outcome,
and saves separate release and ASan results. This focused run does not
replace the full workspace checks.

[Compound keys](../framework/sql_composite_tests.blood) covers all 79
composite_pk methods in this review. CompoundModel declares physical fields,
aliases and the key's component order. Its queryset binds ordered tuple
components, supports null-sensitive relation lookups, and reads and writes
the SQLite rows. The Blood API represents keys as ordered vectors of
strings. The projection tests check key shape and deferred reads.

[Expressions and windows](../framework/sql_expressions_tests.blood) covers
62 expression cases and four window cases. ExprTable binds fields to model
metadata and aliases. The query compiler handles nested expressions,
annotations and correlated references. ExprRecord assigns database
expressions and refreshes saved values. The window cases inspect the
compiled statements and eager results. They do not measure Django's Python
cache. For SQLite plans that reject a correlated expression, the
[rebinding implementation](../framework/expr_rebind.blood) evaluates the
expression with bound keys in a transaction. The first implementation had a 256-key limit. The current
version removes that cap but still executes a query per distinct binding
and remains subject to SQLite resource limits. Raw SQL is restricted to fixture preparation and
tests of explicit raw SQL expressions.

The combined 180 replacements at this step passed fresh Linux SQLite
release and ASan runs with zero skipped, cached or refused cases.

[Aggregation](../framework/sql_aggregation_tests.blood) replaces 91 checks
across aggregation and aggregation_regress. New SummaryQuery operations
cover grouped and filtered metrics, projected aliases, nested membership,
computed ordering and query logging. The SQLite implementation uses a
distinct semijoin for nested membership. Fixtures use integer cents and
nanosecond durations. These conversions test the selected results, leaving
arbitrary decimal precision and other backends outside this evidence.
All 271 replacements through this batch passed fresh release and ASan
runs. A full workspace type check also passed.

[Lookups and ordering](../framework/sql_lookup_tests.blood) covers 33
methods using typed transforms, registered lookups and sort keys.
[Query combinators](../framework/sql_combinators_tests.blood) covers 19
more, including aliases, correlated membership and empty unions.
The 323 replacements through this step passed fresh release and ASan runs.
Two [local regressions](../framework/expr_rebind_tests.blood) separately
exercise 321 distinct bindings and a caller-owned transaction and savepoint.
These regressions are outside the 817.

[Relations](../framework/sql_relations_tests.blood) covers 26 more cases.
FilteredQuery.either() combines compatible branches before rendering.
The exclusions use a correlated NOT EXISTS so a second nonmatching
child cannot reintroduce a parent. The reverse_to() and via_fields()
mappings allow unique scalar keys and explicit intermediary columns.
The tests compare linked rows, multiplicities and generated join types.
These additions do not supply automatic model introspection.
The 26 relation cases and 80 other join checks passed in fresh release
and ASan runs.
