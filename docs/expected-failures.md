# Known upstream failures

The [diagnostic runner](../compatibility/expected_failures.py) keeps seven Django 5.2.20 methods outside passing-method coverage. It executes their unmodified upstream bodies under the upstream `expectedFailure` decorators. The [result observer](../expected/expected_reference.py) records test identity, exception class, the first message line, PostgreSQL SQLSTATE when present and traceback method names. It removes process-specific object addresses. The runner requires the exact methods, failure signatures and originating test frames. A new success, a skip, an unrelated exception or a missing original fails the replay.

The [Blood cases](../expected/diagnostic_tests.blood) use a separate temporary framework workspace. The [array cases](../expected/postgres/array_failure_tests.blood) use a separate PostgreSQL workspace and temporary tables on disposable local servers. Native assertions check the desired results in release and AddressSanitizer. These are diagnostic regressions. None of the seven upstream failures counts as a pass.

| Upstream behavior | Native diagnostic and limits |
| --- | --- |
| The ItalianRestaurant query produces two joins when the test asks for one. | Create parent links that share a primary key. Declare both inheritance links with `DbRelation.parent_key`. The projection automatically drops the unused middle join. Projecting the intermediate ID restores the second join. See the [schema contract](parent-keys.md). |
| Excluding a negated item condition returns orders 1 and 2. | Use the same three groups of item statuses. The ordinary relation filter returns both matching parents. Excluding parents with a nonmatching item returns only order 1. |
| Excluding a list containing only NULL retains both the named and NULL rows. | Compare an empty list after NULL removal with an explicit nullable-list predicate. The latter maps NULL to IS NULL before negation. The [public Q.one_of_nullable predicate](parent-keys.md#nullable-membership) supplies the conversion. |
| After a negative ten-second expiry, Django's signed-cookie session still contains `foo`. | Reopen a newly expired session. Check an existing valid signed cookie as a positive control, then expire it and verify its deletion response. |
| A column in an array for an IN lookup raises TypeError during field preparation. | Build a typed array containing the real ID column, verify matching IDs 1 and 2, then compare with a literal-only control. |
| A scalar subscript compared with an array raises SQLSTATE 42883. | Capture the actual server error for the scalar expression. Use the public [rectangle selector](postgres-arrays.md#choosing-expressions) to keep one row and compare equally ranked arrays. |
| A slice applied after a scalar subscript raises SQLSTATE 42804. | Capture the actual server error, then bind both slice dimensions with the typed rectangle selector and verify the selected rows. This checks an explicit expression, without adding a general nested-slice parser. |

## Reproduce

Use the repository's pinned Blood toolchain, Python 3.12, uv, the [core build dependencies](../README.md) and Docker with local `postgres:16` and `postgres:17` images. The adapter starts its own loopback-only server per version and removes it when finished. Use a new directory for the raw reports.

~~~sh
uv run --project compatibility --locked --extra postgres python compatibility/expected_failures.py --reports /tmp/briar-expected
~~~

For offline replay, pass `--archive /path/to/django.tar.gz` for the locked Django source distribution. The runner verifies its digest and installed version. SQLite runs the four cross-backend originals. Each PostgreSQL server runs those four plus the three array originals. Native SQLite covers the four core diagnostics and each native PostgreSQL profile covers the three array cases. The report directory contains the upstream events, per-mode Blood verdicts and `expected-failures.json`. The [recorded run](../expected/expected-failures.json) explicitly records zero parity credit. Keep these diagnostics separate from production-readiness evidence.
