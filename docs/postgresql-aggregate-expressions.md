# PostgreSQL aggregates across related rows

Use the optional PostgreSQL adapter inside a `sql.Db` scope. The following example assumes a customer table and an invoice model whose `customer_id` is a foreign key to that table.

```blood
let customers = customer.objects()
customers.order_by("name", false)
let paid = PgMetric {
    op: .ArrayAgg, source: .Field("amount_cents"),
    filter: .Some(.Predicate(Q.compare("status", .Eq, "paid"))),
    order_by: [PgOrder.by("-id")],
}
let latest = customers.pg_related_metric(
    "name", invoice.objects(), "customer_id", paid, .Index(0),
)?
```

This issues one query. A lateral subquery aggregates each customer's invoices. The outer query returns one `PgAnnotatedValue` per selected customer, including a null result for customers with no paid invoices. Each result contains `source` and `aggregate` as optional strings. Arrays and JSONB use JSON text. A PostgreSQL null yields `.None`.

## Choosing a projection

* `.Value` returns the complete aggregate.
* `.Index(n)` extracts a single array element. `.Slice(start, stop)` uses zero-based indexes and skips the stop position.
* `.Overlap([100, 200])` retains bigint arrays that contain either value using PostgreSQL's overlap operator.
* `.JsonFlag(0, "paid", true)` retains a JSONB aggregate whose first member has a Boolean `paid` property set to true. A string containing the word “true” does not match.

Use an explicit aggregate order for positional lookups. Source filters and slices are applied before the parent and child rows are matched. A child limit therefore applies to the whole child query. The optional final `parent_filter` argument is a `Q` condition on the parent. It gates participation in the aggregate and preserves the parent row. Filtering the parent QuerySet itself removes rows.

## More query shapes

* `invoices.pg_group_metric("customer_id", paid, .Overlap([100]))?` groups existing invoices by a column and applies the same projections.
* `customers.pg_array_subquery("name", invoices, "amount_cents")?` constructs an array from an independent ordered query. The optional outer-order column instead selects the first primary-key group of the inner query and orders its array aggregate by the specified outer column.
* `q.pg_excluding_metric(candidates, strings, "", ["id"])?` keeps rows whose primary keys occur in a grouped, same-model subquery. A `HAVING` clause excludes the specified StringAgg result. SQL nulls also fail the inequality.
* `paid.with_literal_default(.Integers([]))?` sets a typed default for the full result. The same representation is used by `pg_measure` when a known-empty query avoids a database call.

The grouped and related helpers accept ArrayAgg, StringAgg and JSONBAgg over model fields, field ordering and predicate filters. StringAgg casts its input field to text. Array indexes, slices and lookup predicates operate on native SQL values and reject text defaults. Array and JSON expressions, arbitrary SQL aliases, and nested relation paths are outside these helpers.

For Django 5.2 migrations, `metric.legacy_ordering(orders, mut warnings)?` records a deprecation warning and rejects simultaneous `order_by`. Use `order_by` in new code. For warnings with caller metadata, use the [scoped ordering API](postgres-lifecycle.md). Its [regression test](../postgres/pg_aux_warnings_tests.blood) validates the reported source line independently.
