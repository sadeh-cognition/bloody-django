# SQLite window expressions

Window functions compute values across related rows while retaining each source row. For example, find the two highest salary ranks in each department among employees hired since 2020. A tie can return more than two people.

```blood
let population = employees.objects()
population.filter("hire_date", .Gte, "2020-01-01")
let rank = Window {
    operation: .Rank, partition_by: ["department"], order_by: ["-salary"],
}
let running = Window {
    operation: .Sum, field: "salary", partition_by: ["department"],
    order_by: ["hire_date", "id"],
    frame: .Some(WindowFrame { start: .None, end: .Some(0) }),
}
let q = population.windows([("salary_rank", rank), ("running_salary", running)])
q.filter(Q.compare("salary_rank", .Lte, "2"))
q.order_by(["department", "salary_rank", "name"])
let rows = q.select(mut db, ["department", "name", "salary", "salary_rank", "running_salary"])?
```

The example assumes an [employee model](database.md) with text `department`, `name` and ISO `hire_date` columns and an integer `salary`. The running total includes everyone in the department who passed the hire-date filter. The rank filter affects which rows you see. Use `.RowNumber` with a unique final ordering key such as `id` to cap each department at exactly two rows when at least two employees qualify.

## Query stages

1. `QuerySet.windows([(alias, window), ...])` copies the base query. Use `population.filter_window(rank, .Eq, "1")` to compare an expression without naming it. Existing filters and subqueries on the source define the population. Existing ordering, slicing and distinctness apply to the final result.
2. Optionally add named inputs derived from the source model. Use `compute("upper_name", F.field("name").upper())?` for an [F expression](database.md), `year("hired", "hire_date")?` for a numeric year or `json_key("pay", "details", "salary", .Integer)?` for a JSON key. `json_path("details__salary", .Integer)?` uses the path as its alias. JSON extraction accepts one identifier key and either `.Text` or `.Integer`. These inputs are available to all windows. A window may also use `"hire_date__year"` directly in its partition and order lists.
3. SQLite evaluates all windows over the same population. `partition_by` and `order_by` accept lists of field or input names. Prefix an ordering key with `-` for descending. `order_expressions` appends `(F, descending)` pairs after ordinary keys. An empty partition list covers the whole population. The optional `subtract` field computes e.g. `AVG(age) OVER (...) - age`. Aggregate windows accept a `filter` of type `Option<Q>`. This restricts aggregate inputs without removing result rows.
4. `flag(name, condition, .Case)` adds a boolean after window evaluation. `.Case` maps a false or unknown condition to zero. `.Predicate` retains SQL NULL. Use `filter(Q)` or `exclude(Q)` to combine predicates on base fields, named inputs, windows and flags. `where_q(Q)` returns a filtered copy. `filter_real("percentile", .Gte, 0.75)?` binds a finite real threshold for a numeric comparison. Ordinary numeric Q predicates use integer literals. Independent source predicates, including the source side of an AND with a window condition, restrict the population before ranking. Mixed OR, XOR and negated conditions stay together after ranking. To apply a source predicate to already ranked rows, call `q.qualify(Q.compare("salary", .Lt, "100"))`. The explicit `filter_real` method also operates after ranking.
5. `order_by(["-salary_rank", "id"])` replaces the result ordering. `distinct()` applies to the selected columns. `offset(start)` and `limit(size)` slice the filtered result. Use a unique tie breaker for repeatable paging.
6. `select(mut db, columns)?` returns a typed `bsqlite.RowSet`. `values(mut db, columns)?` converts cells to strings, mapping NULL to empty text. `count(mut db)?` counts projected IDs. Pass the same projection to `count(mut db, columns)?` when counting distinct results. `statement(columns)?` and `count_statement(columns)?` return SQL and bound arguments without executing the query.

Each stage can reference names from earlier stages. A window cannot reference another window in the same list. Names must be unique across stages, including model fields, without regard to ASCII case. `id` and `pk` are reserved. Unselected annotation names are still available for filtering and ordering.

## Functions and frames

| `WindowFn` | Source and arguments |
| --- | --- |
| `Rank`, `DenseRank`, `RowNumber`, `PercentRank`, `CumeDist`, `Ntile(n)` | Omit `field`. The number of buckets must be positive. |
| `Lag(n)`, `Lead(n)` | Supply a source field and a positive offset. Set `default_value` for a missing row. The value is bound using the source field's type. |
| `FirstValue`, `LastValue`, `NthValue(n)` | Supply a source field. Positions start at one. |
| `Sum`, `Avg`, `Min`, `Max`, `Count` | Supply a source field, or omit it for `COUNT(*)`. |

Omitting `frame` preserves SQLite's default. With window ordering, the default frame ends at the current peer group. To get the final value of an entire partition, use `frame: .Some(WindowFrame {})`. The explicit frame defaults to unbounded in both directions. Ranking functions and lag/lead ignore the frame in SQLite.

```blood
let neighborhood = WindowFrame {
    unit: .Rows, start: .Some(-1), end: .Some(1), exclusion: .CurrentRow,
}
let mean = Window {
    operation: .Avg, field: "salary", partition_by: ["department"],
    order_by: ["hire_date", "id"], frame: .Some(neighborhood),
}
let neighbors = employees.objects().windows([("mean_neighbor_salary", mean)])
let results = neighbors.select(mut db, ["name", "mean_neighbor_salary"])?
```

Negative offsets indicate preceding rows, zero means the current row and positive offsets indicate following rows. `.Rows` counts rows, `.Groups` counts groups of equal ordering keys and `.Range` measures distance on the ordering key. A nonzero range distance requires a single ordering key. Use a numeric key for numeric distances. A range start must be nonpositive and its end nonnegative. `.CurrentRow` removes the current row, `.Group` removes the peer group, `.Ties` removes the other peers and `.NoOthers` excludes nothing. Use `WindowFrame.parse(.Rows, .Some("-1"), .Some("1"), "CURRENT ROW")?` for dynamic configuration.

## Relationships and subqueries

* `q.related("classification__code", "classification", classifications, "code")?` adds a scalar input using the declared foreign key. `q.related_count("past_count", past_departments, "employee")?` counts matching child rows. Both use correlated subqueries to preserve the number of input rows. Index the child foreign key for large populations.
* `q.select_in(mut db, "highest", employees.objects(), "id", ["name"])?` selects outer rows with IDs in the one-column window query. For example, `highest` can be `FirstValue` of `id` ordered by descending salary in each department.
* `q.select_correlated(mut db, "hire_date", employees.objects(), ("department", "department"), ["name"], "best_date")?` appends the first inner hire date to each outer row, matching the inner and outer department columns before evaluating windows. Supply an explicit result order for the inner query. Missing matches produce NULL.

## Scope and verification

This read-only API uses SQLite and the framework's existing model metadata. Dates in the tests are ISO strings. Average and distribution outputs are SQLite reals. Decimal fields, automatic relation traversal, arbitrary expressions combining multiple windows, PostgreSQL compilation and window expressions in writes are outside this API. Handle `WindowError.Invalid` for invalid function or frame configuration and `bsqlite.Error` for unknown identifiers, type mismatches and database errors.

The [fixture suite](../framework/db_window_tests.blood), [query tests](../framework/db_window_query_tests.blood) and [validation tests](../framework/db_window_validation_tests.blood) include 64 direct Django 5.2.20 ports. Two related tests exercise eager scalar projection and count SQL shape without Python's lazy object or connection instrumentation. [Additional native checks](../framework/db_window_edges_tests.blood) cover peer groups, argument order, real thresholds and validation. Run `blood test --frozen --engine native db_window*.blood` from `framework`.

