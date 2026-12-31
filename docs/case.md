# Conditional SQL expressions

Use `Case` to choose a value for each row in SQLite. The database evaluates `when` branches in order and returns the first matching value. An unmatched row receives `default_value`, or SQL NULL when the default is omitted.

The following example assumes a [model](database.md) with text fields `name` and `account_type`. It computes a discount without fetching a separate list of accounts for each category.

```blood
let discount = Case { default_value: .Integer(0) }
discount.when(Q.compare("account_type", .Eq, "G"), .Integer(5))?
discount.when(Q.compare("account_type", .Eq, "P"), .Integer(10))?

let query = clients.objects().cases()
query.annotate("discount", discount)
query.filter(Q.compare("discount", .Gt, "0"))
query.order_by("discount", true)
query.order_by("id")
let offers = query.select(mut db, ["name", "discount"])?
```

`QuerySet.cases()` copies the base query. Its existing filters and subqueries restrict the source. Joins add related inputs. Annotations can use earlier annotations. Filters and exclusions on the conditional query apply after annotation. Explicit ordering replaces the base ordering, and each `order_by` or `order_by_f` adds another key. Base distinctness and slicing apply to the final result.

## Values and predicates

`CaseValue` accepts `.Integer(i64)`, `.Text(str)`, `.Boolean(bool)`, `.Expr(F)` and `.Null`. Literal values become bound parameters. Use `.Expr(F.field("price"))` for a column or `.Expr(F.field("price").calc(.Add, F.number(1)))` for an arithmetic expression. `compute(name, expr)` adds a named `F` expression. For example, after computing the discount, call `query.compute("remaining", F.number(100).calc(.Subtract, F.field("discount")))`.

* `CaseValue.date`, `instant`, `clock` and `uuid` encode values as ISO date, RFC 3339 timestamp, time of day and canonical UUID text respectively. `CaseValue.duration(value)?` converts a duration to signed integer microseconds. Submicrosecond input is rejected.
* Conditions use `Q` trees. Use `Q.expression("price", .Gt, F.field("budget"))` for column comparisons. `Q.empty()` is invalid as a branch condition. An empty set in `Q.one_of` is valid and never matches.
* All non-null results must have the same type. Integer foreign keys use the integer codec. Use `Case { output: .Integer }` for an all-null integer expression. An empty branch list is legal when the default or the explicit type determines the output. `CaseType` offers `.Infer`, `.Integer`, `.Text` and `.Boolean`.
* `filter_case("price", .Lte, threshold)` compares a column against a conditional value. `filter` and `exclude` accept predicates against source fields and named annotations.
* `select(mut db, columns)?` preserves SQLite cell types and NULL. `values(mut db, columns)?` converts cells to strings, mapping NULL to the empty string. `statement(columns)?` exposes SQL and bindings. `Case.deconstruct()` and `Case.reconstruct(encoded)?` round-trip the expression tree. `fingerprint()` includes branch order and the explicit output type.

## Per-group and whole-query summaries

Pass grouping keys to `summarize`. An empty key list yields a single summary row. A per-measure `filter` limits one aggregate without removing other groups.

```blood
let query = clients.objects().cases()
query.annotate("discount", discount)
let summary = query.summarize(mut db, ["account_type"], [
    CaseMeasure { name: "accounts", op: .Count, column: "*" },
    CaseMeasure {
        name: "qualifying", op: .Count, column: "id",
        filter: .Some(Q.compare("discount", .Gt, "0")),
    },
    CaseMeasure { name: "maximum", op: .Maximum, column: "discount" },
])?
```

The query's complete annotated rows, including IDs, are filtered, deduplicated if requested, ordered and sliced before grouping. Results are ordered by grouping keys. The aggregate operations are `.Count`, `.Sum`, `.Minimum`, `.Maximum` and `.Average`. Use `distinct: true` for a column. Only an ordinary count accepts `"*"`. `summary_statement(keys, measures)?` returns the SQL and its parameters.

## Related data

* `query.join_parent("writer", authors.objects(), "author_id", ["name"])?` exposes `writer__name`. `query.join_children("reply", replies.objects(), "article_id", ["id", "score"])?` adds `reply__id` and `reply__score`. Both use a left join so an unmatched row retains NULLs for the related columns. Filter each target queryset to enforce access rules. Reverse joins produce one row per match, and joining several independent collections can multiply the rows.
* `query.related_measure("highest", replies.objects(), "article_id", .Maximum, "score")` computes a scalar per parent without multiplying rows. This method accepts count, min, max and sum. Average is available through `summarize`. Supply unsliced, non-distinct querysets to joins and scalar aggregates. Their ordering is ignored.
* `query.member("eligible", "reply__id", eligible_replies, "id")` adds a boolean SQL `IN` expression. `query.select_in(mut db, "chosen", other.objects(), "id", ["name"])?` uses a projected case expression as an outer query's membership filter.

## Updates

```blood
let reclassify = Case { default_value: .Expr(F.field("account_type")) }
reclassify.when(Q.compare("account_type", .Eq, "G"), .Text("P"))?
let source = clients.objects()
source.filter("account_type", .Eq, "G")
let changed = source.update_cases(mut db, [("account_type", reclassify)])?
```

An update runs as one SQL statement. All right-hand expressions read the original row. An omitted default writes NULL for unmatched rows. To keep their values, use a field expression as the default or limit the source query. An unfiltered update applies to every row. Slices, distinct writes, primary key changes, duplicate assignments and joined references are rejected.

Handle `CaseError.Invalid` for invalid expression configuration and `bsqlite.Error` for identifiers, incompatible field types, constraint failures and database errors. This API targets SQLite. The model layer stores text, integers, booleans and foreign keys. A text column used for a URL or email does not add field-specific validation. Decimal, floating-point, blob, file and image model fields are outside this API.

The [fixture cases](../framework/db_case_tests.blood), [group and relation cases](../framework/db_case_extra_tests.blood) and [documentation examples](../framework/db_case_documentation_tests.blood) port Django 5.2.20 tests. [Native regressions](../framework/db_case_edges_tests.blood) check scope, bind order, typing and atomic writes.

