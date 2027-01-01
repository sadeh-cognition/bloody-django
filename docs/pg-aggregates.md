# PostgreSQL aggregates

The optional PostgreSQL adapter adds `QuerySet.pg_measure()` and
`QuerySet.pg_annotate_metric()` in `postgres/pg_feature_aggregates.blood`.
Supply the adapter's `sql.Db` capability in the caller. The examples below
use a model with a text field called `label` and an integer field called
`votes`.

```blood
pub fn popular_labels(choices: QuerySet) -> PgSummary
    needs { sql.Db } fails { sql.Error } {
    let metric = PgMetric {
        op: .StringAgg,
        source: .Field("label"),
        delimiter: .Some(", "),
        filter: .Some(.Predicate(Q.compare("votes", .Gt, "0"))),
        order_by: [PgOrder.by("-votes"), PgOrder.by("label")],
        default_value: .Some(""),
    }
    choices.pg_measure("popular", metric)?
}
```

Source filters, distinct rows, ordering, offsets and limits apply inside
a subquery. The metric's filter applies to the selected rows. Specify
`order_by` inside the metric when element order matters. PostgreSQL does
not guarantee the input order of an unordered aggregate. `PgOrder.by()`
accepts a field or a field prefixed with a minus sign. Use `PgOrder`
directly for computed sort keys.

## Supported inputs and results

- `ArrayAgg`, `JsonbAgg` and `StringAgg` accept distinct inputs and local
  ordering. PostgreSQL requires distinct aggregate sort keys to match
  aggregate arguments. `StringAgg` needs a delimiter.
- `BoolAnd` and `BoolOr` work with predicates and the adapter's 0/1
  boolean fields. `BitAnd`, `BitOr` and `BitXor` accept integer inputs.
- `PgMetric.stat(op, y, x)` accepts two inputs in dependent, independent
  order. The operators cover correlation, population and sample covariance,
  and the nine PostgreSQL `regr_*` statistics. `RegrCount` returns zero for
  empty inputs and rejects a default.
- `PgInput` supports fields, integers, predicates, JSON key extraction
  and presence tests, concatenation, substring, left padding, and one
  forward foreign key with a declared target model. The adapter checks
  identifiers and binds input values, delimiters, defaults, and JSON keys
  as query parameters. `PgMetric.validate(alias)` reports argument errors
  before execution. SQL execution converts these errors to `sql.Error.Usage`.
- `PgSummary` contains the alias and an optional string. SQL NULL produces
  `.None`. Arrays and JSON aggregates return JSON text suitable for
  `std.json.decode`. Other scalars use PostgreSQL text output. Supply
  `default_value` in the same representation. For an empty array use
  `.Some("[]")`. A plain `model.objects().none()` or a zero limit can
  return the empty result without contacting the server.
- `pg_annotate_metric("label", metric, .ByPrimaryKey)` returns one
  `PgAnnotatedValue` per primary key, with the projected source column
  and aggregate as optional strings. `.Partition("category_id")`
  requests a window partition. Both forms return rows in primary key
  order. Window mode rejects distinct inputs and aggregate-local ordering.

## Scope of verification

The native cases in `postgres/pg_feature_aggregate_tests.blood` correspond
to 63 methods in Django 5.2.20's `postgres_tests.test_aggregates`.
Each database scenario uses its own connection pool and transaction,
with temporary tables dropped on commit. A test layer counts calls to
the SQL driver for the empty-input scenarios. The extra binding and
validation regression has no upstream method label.

The remaining cases include nested array and JSON lookups, correlated
aggregate subqueries, Python deprecation warnings and implicit aliases,
and typed expression defaults. This adapter does not provide Django's
dynamic expression subclassing or automatic Python result conversion.
