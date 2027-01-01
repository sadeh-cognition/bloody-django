# PostgreSQL ranges

Use these `briar` APIs from the [optional PostgreSQL adapter](../postgres/) to store and filter intervals. The database supplies `int4range`, `int8range`, `numrange`, `daterange` and `tstzrange`. No extension is needed. The following example runs under an existing `sql.Db` service connected to PostgreSQL.

```blood
priv fn range_example() needs { sql.Db } fails { sql.Error } {
    let dates = PgRangeField.new("dates", .Date)
    let column = dates.ddl()?
    let _ = sql.exec("CREATE TABLE visits(id serial PRIMARY KEY, $column)", [])?
    let visits = PgRangeQuery { table: "visits" }
    let stay = dates.pair(("2026-01-03","2026-01-07"))
    let id = visits.insert([(dates.clone(), .Some(stay))])?
    assert visits.ids(dates.contains("2026-01-06")?)? == [id]
    assert visits.ids(dates.contains("2026-01-07")?)?.is_empty()
}
```

## Building and reading intervals

`PgRangeValue` stores optional text endpoints, brackets and an empty flag. PostgreSQL casts the bound parameters to the field's element type. A field in an inserted row has type `Option<PgRangeValue>`.

| Input | Meaning |
| --- | --- |
| `.None` | SQL NULL |
| `.Some(PgRangeValue.empty_range())` | An interval with no members |
| `.Some(PgRangeValue { bounds: "()" })` | No lower or upper limit |
| `.Some(PgRangeValue { lower: .Some("5") })` | At least 5 |
| `.Some(PgRangeValue.numbers(5,15,"(]"))` | Greater than 5 and at most 15 |

The default bounds `[)` include the lower value and exclude the upper one. Decimal and timestamp fields allow a different default via `field.with_bounds(.Some("[]"))?`. This affects `pair`, `integer_pair` and `formfield`. A separately constructed range retains its explicit brackets on insertion.

`query.values(field)?` returns the server's canonical intervals ordered by integer `id`. PostgreSQL canonicalizes inclusive discrete upper endpoints to the next exclusive value. It always opens an infinite bound. Timestamps are read as RFC 3339 UTC. For local inputs, set the intended session time zone. Use ISO dates and timestamps in the supported Blood clock range.

## Filtering

- `field.compare(.Overlap, interval)?` tests overlap. Other operators cover equality, containment, adjacency, strictly left/right and non-extension on either side.
- `field.contains(value)?` tests membership. `contains_column` compares another interval or its lower endpoint. `endpoint` supports comparisons on the lower or upper value. `flag` tests NULL, empty, unbounded and inclusive endpoints.
- `PgRangePredicate.within("amount", .Decimal, limit)?` checks a scalar field against a bound range. `within_related` follows a foreign key to the parent table's range column.
- Combine predicates with `and_where`. `exclude()` keeps rows where the original predicate was false or unknown. Pass the resulting predicate to `query.ids` for the matching keys in ascending order.

## Form validation

```blood
priv fn parse_limits() fails { PgRangeValidationError } {
    let input = PgRangeField.new("limits", .Decimal).formfield(false)
    let values = input.clean_pair(["1.25", "7.50"])?
    if values is .Some(range) { range.validate_max("10")? }
}
```

`clean_pair` accepts strings and `clean` accepts tagged integer or string inputs. A missing endpoint produces an open interval. Two missing endpoints produce either a required-field error or `.None`. Decimal comparison uses exact digits from `DbDecimal`. Calendar inputs support ISO or `MM/DD/YYYY` dates with optional local `HH:MM[:SS[.ffffff]]` times for timestamp fields. Integer form inputs use signed 64-bit values. The database enforces the narrower limit for int4range. Validation returns a code and message. Use `has_changed` for text inputs and `input_changed` for mixed types.

## Scope and tests

The adapter uses single identifiers and an integer primary key called `id`. It operates separately from SQLite model migrations, widget HTML and the framework's form renderer. Multiranges, automatic model introspection and localized calendar widgets are outside the current API. The [range tests](../postgres/pg_range_tests.blood) use session-private temporary PostgreSQL tables for database-backed cases and pure Blood checks for the corresponding Django simple tests.

Run `python3 postgres/test_pg.py --version 16 --upstream` or swap the version for `17` with that Docker image installed locally.
