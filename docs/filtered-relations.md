# Filtered relations on SQLite

Use `FilteredQuery` to attach a predicate to a join's SQL `ON` clause. This is useful when counting matching children while retaining parents that have no matches. Each use of a different alias can select a different subset of the same table.

Assume that `author` and `book` are `Model` definitions and that `book.author_id` is a foreign key to `author`. The catalog follows the same conventions as [prefetching](prefetch.md).

```blood
let catalog = [DbRelation.reverse(author,"book",book,"author_id")?]
let query = author.objects().filtered_relations(catalog)
let condition = Q.compare("book__state",.Eq,"available")
let matches = query.relation("available_books","book",condition)?
let values = matches.order_by(["pk","available_books__pk"])
    .project(["name","available_books__title"])?
let rows = values.select(mut db)?
```

The left join produces one row per matching book. Authors with no available books get an SQL NULL in the second column. `select` preserves NULLs and type tags. The text convenience methods `values` and `flat` render NULL as an empty string. `values.statement()` reports SQL and the parameter count without including input values.

## Building the query

- `relation(alias,path,condition)` is shorthand for `annotate(alias,FilteredRelation.new(path,condition)?)`. The default condition is empty. The query builders return new values. The underlying `QuerySet` retains its filters and subqueries. Ordering and slicing are applied to the joined rows.
- Write the original relation path in the condition and use its alias in subsequent filters, joins, selections and ordering. The paths `book__editor` and `available_books__editor` can therefore designate different joins. Use `pk` or `id` to refer to an object's primary key.
- Alias names must be distinct identifiers and may not conflict with root fields or relations. Field names and relation paths are resolved through the supplied metadata. Literal values use SQL parameters.
- The planner emits joins only for referenced aliases and their dependencies. An unused alias leaves the root result unchanged. Nested lookups can follow forward keys, reverse keys and [many-to-many links](database.md). A relation's `scoped` predicate always restricts the target before the join.
- `Q.expression` can compare fields using `F` expressions. For computed boolean expressions, use `query.when(alias,path,condition)` with a `DbCondition`. The optional fourth argument requests an explicit boolean SQL CASE. The planner orders sibling joins before conditions that refer to them. Cyclic dependencies raise `JoinError`.

```blood
let has_book = Q.compare("available_books",.IsNull,"0")
let authors_with_books = matches.filter(has_book).distinct()
let authors_without_books = matches.exclude(has_book)
let count = authors_with_books.count(mut db)?
```

Use `"1"` for IS NULL and `"0"` for IS NOT NULL. A non-nullable forward foreign key normally uses an inner join. A reverse or nullable path normally uses an outer join. An explicit presence test can promote the join to an inner join. `exclude` removes root IDs through a subquery, so a second nonmatching sibling cannot restore an excluded parent. Negating the condition inside `relation` changes the set of joined children instead.

## Related rows and aggregates

```blood
let selected = matches.select_related(["available_books"]).order_by(["pk"])
let result = selected.fetch(mut db)?
for i in 0..result.rows.len() {
    let owner = result.rows[i].id
    let book_or_none = result.related(i,"available_books")?
    // Each matching row has its own related snapshot.
}

let input = matches.summaries(["id","name","available_books__id"])?
let totals = input.group(["id","name"],[("total",Metric.of(.Count,"available_books__id"))])?
let counts = totals.select(mut db)?
```

`fetch` reads selected snapshots in one statement, including paths such as `available_books__editor`. A missing target returns `None` from `related`. The `one` accessor raises `MatchError.NotFound` in that case. `defer_related(mut db,path,fields)` returns root snapshots paired with optional `DbInstance` objects. Calling `load` on an omitted field performs a scoped read and caches its result.

Use `summaries` to pass an explicit projection to [aggregates](database.md). Counts of a nullable related ID return zero for a missing match. Independent one-to-many joins can multiply the rows even with ON predicates. For a count of unique children, use the distinct option of `Metric.of`.

## Boundaries

- This API executes SQLite reads. It has no row-locking clause, generic foreign keys, arbitrary SQL fragments or PostgreSQL renderer.
- `combine` supports set operations on full root projections of the same model. `members_of` uses an ID subquery. A nested queryset cannot be used directly inside a join predicate.
- `only` is a root value projection. `prefetch_paths` uses the distinct membership of the filtered query and normal prefetch ordering. Both reject filtered alias paths. For a filtered alias use `project`, `fetch` or `defer_related`.
- Aliases are reused across chained predicates. Exclusion is evaluated against root membership. The API does not reproduce every implicit Django join reuse or multi-valued exclusion rule.
- The implementation limits the plan to 63 related joins, including bridge tables. SQLite's normal case-folding and numeric conversion rules apply.
