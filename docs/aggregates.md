# SQLite aggregates and annotations

`QuerySet.summaries()` captures the current queryset, including filters, ordering, distinct rows and any slice. Its `SummaryQuery` result is immutable. Use `group` to pick the grouping keys, `annotate` to group by the original model and its local computed fields, or `aggregate` to return a single set of named results. Building a query does no database I/O.

## Count related objects and summarize their values

In this example `publisher` and `book` are [models](database.md). The book has an integer `pages` column and a foreign key `publisher_id`. The query keeps publishers with no books and uses zero for their total page count.

```blood
let relation = DbRelation.reverse(publisher, "books", book, "publisher_id")?
let rows = publisher.objects().summaries()?.join(relation)?
let pages = Metric.of(.Sum, "books__pages").fallback(Metric.scalar(DbExpr.number(0)))?
let long_books = Q.compare("books__pages", .Gt, "400")
let totals = rows.annotate([
    ("titles", Metric.of(.Count, "books")),
    ("long_titles", Metric.of(.Count, "books", .Some(long_books))),
    ("pages", pages),
])?
let ranked = totals.filter(Q.compare("titles", .Gte, "2"))?.order_by(["-pages", "id"])?
let results = ranked.project(["name", "titles", "long_titles", "pages"])?.select(mut db)?
```

`select` executes one parameterized SQL statement and returns `bsqlite.RowSet`. Use `results.cell(row, column)` to distinguish `.Some(.Null)` from empty text, zero, and an absent cell. `statement()` exposes the generated SQL and its ordered parameter values for diagnostics. Avoid logging sensitive bindings.

Use the same totals as input to another aggregate. Passing an empty name derives the default alias, in this case `titles__avg`.

```blood
let averages = totals.aggregate(mut db, [("", Metric.of(.Average, "titles"))])?
```

`aggregate` returns `Vec<(str, bsqlite.OwnedVal)>` in requested order. With no requested measures it returns an empty vector. For further composition, `totals.group([], measures)?` builds a one-row query. Empty input yields zero for `Count` and SQL NULL for other reductions unless a fallback is provided. Grouping by one or more columns yields no rows on empty input.

## Build expressions

- `Metric.of(op, column)` accepts `Count`, `Sum`, `Average`, `Minimum`, `Maximum`, `Variance`, `StdDev`, `SampleVariance` and `SampleStdDev`. The unsuffixed statistics describe the population. Sample statistics return NULL with fewer than two non-null observations.
- `Metric.of(.Count, "*")` counts rows, including those with NULL values. `Metric.of(.Count, "books")` counts matching identifiers. Only the latter accepts a filter. Set the fourth argument to `true` for distinct counts, averages or sums.
- `Metric.calculate(op, expression, filter, distinct, condition)` evaluates a `DbExpr` for each input row. An optional condition wraps it in `CASE WHEN … THEN … END`. The separate filter restricts the rows used by the aggregate.
- `Metric.pair` and `Metric.apply` combine reduced values with [database functions](db_functions.md). `Metric.scalar` accepts a literal or expression over the grouping keys. `fallback` applies SQL `COALESCE` and can use another aggregate. Count rejects a default.
- Give complex expressions explicit aliases. Avoid duplicate names, including case-only differences. Use the same identifier rules as models. Names beginning `__briar_stat_` are reserved for statistics.
- Integer division truncates toward zero. Use a real literal or `.apply(.AsReal)` for fractional results. SQLite controls the returned type tag, including for defaults. Model fields have no built-in fixed-point currency or duration codec. The tests use integer cents and nanoseconds and ISO date/time text.

```blood
let price = DbExpr.field("price_cents").pair(.Divide, DbExpr.real(100.0))
let mean = Metric.calculate(.Average, price)
let scaled = mean.pair(.Multiply, Metric.scalar(DbExpr.real(1.05)))
let values = book.objects().summaries()?.group(["publisher_id"], [("adjusted", scaled)])?
let expensive = values.filter_real("adjusted", .Gt, 29.95)?
```

## Join and filter in the intended order

`join` takes a [DbRelation](prefetch.md). Use `DbRelation.forward`, `.reverse` or `.many`, and optionally `scoped` to restrict visible targets before the outer join. For nested joins supply the previously joined path as the second argument, for example `rows.join(authors, "books")?`. Related fields then use paths such as `books__authors__age`. Joining independent multi-valued paths multiplies rows. Use distinct identifiers for counts, or aggregate each branch separately and correlate its grouped result with `lookup`.

Each `filter(Q)` constrains the current stage. Filter before grouping to change which input rows count. Filter the grouped query to select groups by their results. A metric's own filter affects just that metric. Use `filter_real` for real-valued thresholds because ordinary `Q` conditions bind numbers through the integer codec.

`project(names, true)` selects distinct combinations. Both projection and grouping discard access to omitted columns and relation metadata. Finish joins first. Order the final query explicitly for deterministic results. `count` and `exists` operate on the current stage.

## Correlated subqueries

`lookup` adds one selected value or NULL, `mark_exists` adds a boolean and `in_query` filters by membership. Correlation pairs are written in outer-column, inner-column order. Empty pairs describe an uncorrelated query. Include a tie breaker when several rows can match. The inner plan, including any prior grouping or slicing, is evaluated logically before applying the correlation.

```blood
let books = book.objects().summaries()?
let recent = publisher.objects().summaries()?.lookup(
    "latest_title", books, [("pk", "publisher_id")], "name", ["-pubdate", "-pk"],
)?
```

## Scope and verification

This API targets SQLite. The simpler `DbSelection.group_by` supports both SQLite and PostgreSQL. SQLite statistics use two passes with a window mean and centered squares. They require a window-capable SQLite build with math functions and use floating-point arithmetic. The query builder uses explicit joins and derived tables. It does not infer relation paths, automatically prune unused annotations, or reproduce Django's query compiler internals. Very deep plans remain subject to SQLite parser, column and parameter limits.

The [fixture](../framework/db_aggregate_tests.blood), [library](../framework/db_aggregate_library_tests.blood), [expression](../framework/db_aggregate_expressions_tests.blood), [filter](../framework/db_aggregate_filter_tests.blood) and [subquery](../framework/db_aggregate_subquery_tests.blood) tests cover 80 named Django 5.2.20 methods. [Four additional tests](../framework/db_aggregate_edges_tests.blood) exercise centered statistics, scoped many-to-many links, invalid projections and nested parameter numbering.

From `framework/` run `blood test --frozen --engine native db_aggregate*.blood`.

## Count planning

`SummaryQuery.count_statement()` and `AnnotatedQuery.count_statement()` return the SQL and parameters used by `count()`. For an unsliced base table, scalar annotations can be omitted from a count, together with any parameters they introduced. A plain grouped reduction over one unscoped relationship retains its grouping and joins, while omitting unreferenced aggregate columns from the count. If another operation changes the query, the planner falls back to counting the full result so that a filter on an annotation, a distinct projection, or a slice still affects the answer.
