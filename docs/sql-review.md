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
