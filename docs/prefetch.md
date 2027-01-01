# Loading related rows in SQLite

Use `QuerySet.prefetch_paths` to fetch several levels of relations without issuing a query for each owner. Use `QuerySet.prefetch_related` with `Prefetch` objects for scoped queries, ordering, aliases and per-owner slices. Both defer reads until `fetch`, `get` or `in_bulk`.

## Relations and visibility

Suppose `articles` has an integer foreign key `author_id` to `authors`, and a [ManyToMany](database.md) relation `article_tags` connects articles to tags. The following catalog exposes both directions of the author foreign key. Its `tags` relation only exposes rows with `published` set to true.

```blood
let catalog: Vec<DbRelation> = [
    DbRelation.forward(articles, "author", "author_id", authors)?,
    DbRelation.reverse(authors, "articles", articles, "author_id")?
        .scoped(Q.compare("published", .Eq, "1")),
    DbRelation.many("tags", article_tags)?
        .scoped(Q.compare("published", .Eq, "1")),
]
let people = authors.objects()
people.filter("active", .Eq, "1")
let plan = people.prefetch_paths(catalog, ["articles__tags"])
let result = plan.fetch(mut db)?
for author in result.rows {
    for article in result.related(author, "articles")? {
        let tags = result.related(article, "articles__tags")?
        let title = article.value("title")?
        // Use the title and tags here.
    }
}
```

The path used to read the cache is the full destination path. Its owner is the immediate parent row. For example, `articles__tags` belongs to an article. The catalog matches the exact source model and a relation name. A reverse unique foreign key represents a single object. For the other direction of a many-to-many relation, register `DbRelation.many("articles", article_tags.reverse())?`.

**Authorize every direction you expose.** A root filter applies to roots only. A scope on a relation restricts its target rows even with a custom queryset or a join. It has no effect on a separately registered reverse relation. Scopes constrain rows. Each returned record contains every declared field, including the scalar foreign key of a hidden related row. Select safe fields for template and API output.

## Custom queries and slices

```blood
let latest = articles.objects()
latest.order_by("published_at", true)
latest.limit(3)
let plan = people.prefetch_related(catalog, [
    Prefetch.using("articles", latest, "recent"),
    Prefetch.new("recent__tags"),
])
let result = plan.fetch(mut db)?
```

This example loads the three most recent visible articles **per author**. A window partitions child rows by the owner key before applying the offset and limit. The alias `recent` stores a separate result and must be declared before traversing it. Use `Prefetch { path: "articles", to_attr: "posts" }` when only the name changes. The same relation can be loaded under several aliases. An alias cannot shadow a model field or a registered relation. Combining an existing path with a later custom queryset for the same destination raises `PrefetchError.Invalid`.

* `plan.add(lookup)` appends a lookup. `plan.add_nested(branch, children)` accepts child paths relative to the branch's destination. `plan.clear()` removes prefetch paths and retains any explicit joins. `plan.validate()?` checks the path plan without executing SQL.
* `plan.filter(Q)` and `plan.exclude(Q)` constrain the roots. `plan.select_related("author")` joins a single-valued first hop into the root statement. A nullable or out-of-scope target yields an empty relation and preserves the root. Nested paths reuse the joined rows.
* `plan.get(mut db, condition)?` requires one root. `plan.in_bulk(mut db, ids)?` takes an unsliced plan and returns the same result type. Use `result.by_id()` to index the roots. `MatchError.NotFound` and `MatchError.Multiple` distinguish missing and ambiguous single matches.
* `result.related(owner, path)?` returns a list. `ids`, `count`, `exists`, `first` and `one` take the same arguments. These calls use the cache only. An unknown path or owner raises a usage error. An empty loaded relation has zero rows.
* `row.get("name")?` returns an optional string. `row.value("name")?` requires a non-NULL value. `row.id` is an integer. `prefetched_record<MyRecord>(row)?` verifies the declared `DBRecord` model and decodes a non-nullable record.

## Existing rows and query cost

```blood
let rows = people.instances(mut db)?
let result = prefetch_related_objects(mut db, authors, rows, catalog, [
    Prefetch.new("articles"),
])?
```

The caller supplies authorized records from the same model and database. `prefetch_related_objects` skips the root query. `result.extend_rows(mut db, more_rows)?` returns a new snapshot that retains the same plan and fetches missing owner keys. Its statement trace covers only this addition. Repeated root IDs with changed data are rejected. Re-run the original plan after changes to the database or permissions. Caches are local snapshots with no automatic invalidation.

Ordinarily there is one root SELECT plus one SELECT per distinct prefetched path and batch. By default a batch includes up to 500 unique owner keys. `plan.batch(100)?` changes this cap. Empty or entirely NULL levels skip child queries. `result.query_count()` and `result.statements` expose executed statements, paths and binding counts, without parameter values. Add indexes on reverse foreign keys and use `ManyToMany.ensure_indexes` for intermediary tables.

The root query and caches are materialized in memory. Batching limits the size of child queries. For large collections, page the root queryset. When a consistent snapshot across queries is required, use a database transaction. This API supports SQLite integer primary keys and explicitly registered relations. It does not implement generic foreign keys, multi-database routing, automatic manager lookups or a streaming iterator.

The [main tests](../framework/db_prefetch_tests.blood), [object tests](../framework/db_prefetch_objects_tests.blood) and [custom paths](../framework/db_prefetch_custom_tests.blood) exercise Django 5.2.20 examples. [Additional tests](../framework/db_prefetch_edges_tests.blood) cover access scopes, missing keys, alias validation and cache lifetime.

## Generic prefetch warnings

The [legacy generic prefetch adapter](../framework/checks_content_prefetch.blood)
emits a deprecation warning and delegates to the batched lookup. It receives
its caller location explicitly. Django's two warning tests check automatic
attribution to the calling file. Their definitions remain pending until the
Blood implementation can discover that location independently. A standalone
regression checks the warning and both query directions.
