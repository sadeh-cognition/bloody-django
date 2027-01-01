# PostgreSQL exclusion constraints, checks and unique indexes

The [PostgreSQL adapter](../postgres/pg_exclusion.blood) can enforce reservation conflicts, range boundaries and other invariants in the database. These APIs require the PostgreSQL package and a connection providing `sql.Db`. Install constraints in a migration under a trusted schema search path. The adapter does not install extensions on the application's behalf.

## Reject overlapping reservations

Assume a PostgreSQL table with a `tstzrange` column, an integer room number and a non-null cancellation flag. The integer equality operator in a GiST index needs the PostgreSQL `btree_gist` extension. Ask the database administrator to enable it in a trusted, visible schema first. The model describes an existing table. Using `.Text` for the range lets callers supply PostgreSQL range input strings.

```blood
let model = Model { table: "reservation",fields: [
    Field { name: "datespan",kind: .Text },
    Field { name: "room",kind: .Integer },
    Field { name: "cancelled",kind: .Boolean },
]}
let rule = PgExclusion {
    name: "active_room_overlap",
    expressions: [
        PgConstraintTerm { expression: .Column("datespan"),op: .Overlaps },
        PgConstraintTerm { expression: .Column("room") },
    ],
    condition: .Some(.Flag("cancelled",false)),
    violation_error_code: .Some("room_taken"),
}
rule.add(model)?
assert model.pg_has_constraint(rule.name)?
```

All comparisons must hold for two rows to conflict. Both rows must meet the condition. Terms default to equality and can also express adjacency or overlap. Use `.TimestampRange("start","finish")` for a half-open range constructed from two timestamps with time zone. `rule.clause(model)?` returns the complete constraint fragment for a new table. Reverse a migration with `rule.remove(model)?`.

The default is a non-deferrable GiST constraint. Set `deferrable: .Some(.Deferred)` to check at transaction end. Call `rule.set_mode(.Immediate)?` inside the same transaction to check pending changes early. Handle write and commit errors, including errors raised while changing modes. PostgreSQL can apply a mode change to multiple constraints sharing a name, so assign distinct names.

## Check proposed values

```blood
let row = PgCandidate { values: [
    ("datespan","[2027-01-21 10:00:00+00,2027-01-21 12:00:00+00)"),
    ("room","6"),("cancelled","false"),
]}
let issue = rule.validate(model,row)?
```

Validation compares a proposed row against stored rows with PostgreSQL operators. It returns an optional violation with a message and optional code. The adapter binds the values as JSON and lets PostgreSQL convert each string to the column type. Malformed input can raise a database error. Concurrent writers can race with a validation query, so keep the database constraint installed.

Supply the complete proposed row, including unchanged values. Set `pk` on update to exclude the row itself. The API assumes an integer `id` key. Missing values use the model's literal `default_value`, otherwise SQL NULL. Use `nulls` for explicit NULLs. Supply computed defaults explicitly. A `.Generated("target","source")` expression supports a generated column that copies another column unchanged. Excluding a referenced field in `row.exclude` skips that exclusion or uniqueness check.

## Other operations and boundaries

* `PgCheckConstraint` supports integer range containment and bounds, containment between two columns, integer array containment and first-dimension length. A SQL NULL check result is accepted.
* `PgUniqueIndex` supports equality terms, optional operator classes, covering columns and partial predicates. Use `model.pg_constraint_index(name)?` to inspect the index method, uniqueness, operator classes, covering columns and presence of a predicate.
* `PgExclusion.check(model)` reports missing local fields and foreign traversals. It does not resolve every field transform or verify operator types. PostgreSQL checks type and access-method compatibility at creation.
* `deconstruct()` and `PgExclusionOptions.build()` round-trip typed migration options. `PgExclusion.from_json()` accepts a narrower configuration format with column names, F references, boolean Q conditions and the three comparison operators. Treat all schema declarations as trusted migration input. No arbitrary SQL fragments are accepted.

For example, the following declaration is equivalent to the reservation rule above.

```json
{
  "name": "active_room_overlap",
  "expressions": [["datespan", "&&"], ["room", "="]],
  "condition": {"Q": {"cancelled": false}},
  "violation_error_code": "room_taken"
}
```

## Verification

Run the [PostgreSQL suite](postgres-ports.md) with `python3 postgres/test_pg.py --upstream --version 16` and repeat with version 17. The [constraint cases](../postgres/pg_exclusion_tests.blood) use temporary tables, transactional DDL and a transaction-scoped lock for isolated extension setup. Declaration tests use typed metadata and the JSON input boundary. Python's heterogeneous equality with `mock.ANY` has no direct counterpart in this typed API.
