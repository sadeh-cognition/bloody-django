# Computed columns and aliases in SQLite

Call `annotated()` on a scoped [QuerySet](database.md). It returns an immutable `AnnotatedQuery` built on [SummaryQuery](aggregates.md). Each operation returns a new plan. SQL runs when you request rows, a count, an aggregate, date buckets or an update.

## Calculate a field once in the query definition

Suppose `book` has fields `title`, `pages`, `publisher_id` and an ISO date `pubdate`. The next query lists books with at least 60 reading minutes, sorted by decreasing duration.

```blood
let books = book.objects().annotated()?
let duration = DbExpr.field("pages").pair(.Divide, DbExpr.number(2))
let long_books = books.alias("minutes", duration)?
    .filter(Q.compare("minutes", .Gte, "60"))?
    .order_by(["-minutes", "id"])?
let titles = long_books.values(["title"])?.select(mut db)?
let visible = long_books.annotate("minutes", DbExpr.field("minutes"))?
let details = visible.values_list(["title", "minutes"])?.select(mut db)?
```

An `alias` is available for filtering, ordering and other expressions. The first result has one column. The second query promotes the alias with `annotate` so it can also appear in the output or a terminal `aggregate`. A replacement expression resolves against its previous value. Model fields, `id` and `pk` cannot be overwritten.

Both `values` and `values_list` specify an ordered selection. Read its names with `columns()` and its typed SQLite cells with `select(mut db)`. Primary key references resolve to `id`. Duplicate output columns are rejected. Adding a visible annotation appends it to a prior selection. Use `result()` to hand the selected columns back to a `SummaryQuery`.

## Group, compare and correlate

```blood
let dated = books.year("published", "pubdate")?
let summaries = dated.values(["published"])?
    .measures([
        ("titles", Metric.of(.Count, "id")),
        ("total_pages", Metric.of(.Sum, "pages")),
    ])?
    .order_by(["published"])?
let annual = summaries.select(mut db)?

let longest = books.subquery("longest_title", books,
    [("publisher_id", "publisher_id")], "title", ["-pages", "id"])?
let rows = longest.values(["title", "longest_title"])?.select(mut db)?
```

`metric` adds one reduction and `measures` adds several in one grouping stage. Pass `true` as the last argument to hide the resulting columns. Without a prior projection, groups contain the original model columns and computed expressions. After `values` the selected columns define the group. After grouping, only keys and reductions are available. Put independent reductions in one `measures` call and order the resulting groups explicitly.

`join` takes an explicit `DbRelation`. A second join to the same table needs its own relation name. A join across several one-to-many paths can multiply rows. Use distinct counts or independent subqueries where appropriate. `subquery` compares outer and inner column pairs and takes the first matching value in the requested order, returning NULL for no match. Supply a tie breaker when several rows can match. `mark_exists`, `mark_in` and `in_query` support Boolean membership and filtering.

Use `matching` for typed `DbCondition` expressions, `compare_fields` for field comparisons, `flag` for a Boolean result and `choose` for a conditional value. A query-local transform like `books.transform("trim", .Trim)?.transform("length", .Length)?` lets `DbExpr.field("title__trim__length")` resolve in an annotation. Only the closed [function set](db_functions.md) is available. For dates, `year` extracts the calendar year, `add_seconds` uses whole seconds and `dates` or `datetimes` generate [date buckets](calendar_queries.md) over visible or hidden text columns. Timestamp buckets use UTC or a fixed offset in minutes.

## Defer fields and apply updates

`only` and `defer_fields` control which model columns load alongside annotations. They require a model result. `get(mut db)` fetches exactly one row. `row.load(mut db, "pages")` reads a deferred field on demand and caches the result. Deferred loads reapply the original `QuerySet` scope and primary key. Apply access restrictions to that queryset before calling `annotated()`. Later annotation filters do not become access restrictions for a deferred read.

```blood
let revised = books.filter(Q.compare("publisher_id", .Eq, "3"))?
    .alias("next_pages", DbExpr.field("pages").pair(.Add, DbExpr.number(1)))?
let changed = revised.update_from(mut db, "pages", "next_pages")?
```

`update_from` snapshots primary keys and replacement values, checks the values and runs one bound update per row in `db_atomic`. A failing write rolls back the batch. Memory use grows with the number of matches. The destination must be a non-key model field. Joins, grouped plans, distinct or sliced bases and correlated annotations are excluded. This path does not run model hooks.

## Boundaries and verification

This API targets SQLite. Existing REAL columns represented by integer metadata require their names in `annotated(["rating"])`. This hint changes expression typing and leaves schema generation unchanged. Decimal conversion, automatic relationship discovery, Python model objects, multi-table inheritance, backend-specific DISTINCT ON and arbitrary SQL functions are outside this layer. Boolean values use SQLite integers and NULL remains distinct from empty text.

The native tests use the fixtures from Django 5.2.20 `annotations/tests.py`. From the framework directory run `blood test --frozen --engine native db_annotated_*_tests.blood`. Separate regressions exercise atomic rollback, update guards, immutable alias replacement, scoped deferred access and integer overflow.

