# Reviewing the depth of named adaptations

A comparison has two separate execution results and a mapping between them.
Successful executions establish that both tests passed. Review the
mapping to determine whether the Blood test observes the same behavior.

## Repaired cases

[41 recorded replacements](../compatibility/audits/shallow-5083def.csv)
cover the following cases. The previous source locations and normalized
body hashes refer to [5083def](https://github.com/sadeh-cognition/bloody-django/tree/5083def).

| Cases | What is exercised |
| --- | --- |
| 37 static-file methods | [Asset processing](static-postprocessing.md) on the Django fixtures, including reading changed files, dependency resolution, missing entries, import loops and output bytes. |
| 1 multi-table save | The public save operation updates three inherited tables with parent pointers. The test checks its statement count, SQLite row changes and persisted values. |
| 1 schema change | Removing an explicit through model from a many-to-many field must fail with the expected compatibility error. |
| 2 lookup errors | The query path resolver reports available names from model metadata, including visible reverse lookups and excluding hidden relationships. |

The save operation reports its own statement count. The separate SQLite
row count does not detect redundant reads. Automatic redesign of a join
table still requires a separate schema operation. Public names in a
diagnostic do not imply automatic SQL joins.

## Screening report

The [SQL review](sql-review.md) tracks which of the initial 817 SQL checks have moved to ORM APIs.

Run `python3 scripts/audit_test_depth.py` from the checkout. The command
checks for restoration of any of the 41 earlier bodies and reproduces
the [review list](../compatibility/audits/test-depth-review.csv) from
source. Use `--write` after inspecting changes. This screen adds zero
passes and assigns no automatic failures.

| Pattern | Cases | What to check |
| --- | ---: | --- |
| Direct SQL with basic helpers | 782 | Compare each query with the original operation. Where Django tests ORM compilation, call the public builder and verify its generated statements and returned data. Preserve cases where the original interface really is SQL. |
| Operation writer only | 44 | Check deconstruction, serialized arguments and output imports against migrations, including round trips and error paths. |
| Create-table SQL only | 42 | Determine whether the original asserts actual schema state. Run such migrations on a disposable database and inspect constraints and data. |
| Literal success branch | 2 | Both branches are guarded. One requires OutputFieldIsNoneError. The other requires IntegrityError on the intermediate model. Each has an explicit failure branch. |

The scan sees call names in test bodies. It cannot infer behavior inside
helpers, prove semantic equivalence, or identify every missing assertion.
Compare fixtures, public entry points, error types, side effects and
observable results for each method before accepting a mapping. A useful
negative control is a plausible implementation change that should cause
just the target assertion to fail. Rerun the unaltered code after each
experiment. The 905 review candidates are separate from the 84 definitions
with no standalone pass and from the historical shared-body audit.

## Additional runtime checks

[Companion checks](../depthchecks/README.md) supplement this screening.
They exercise SQLite query results, membership on PostgreSQL 16 and 17,
SQLite catalog and schema transitions, and migration operation generation.
Each probe runs in its own suite outside the named Django inventory. These
observations add no independent pass and leave the screening list intact.
