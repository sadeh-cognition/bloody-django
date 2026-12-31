# Nested SQLite joins

Start with a normal `QuerySet` and a catalog of `DbRelation` entries. Call `joined(catalog)` to get an immutable query plan. Use `select_related` on that plan when the application needs related rows in the same SQL statement.

```blood
let author = Model { table: "author", fields: [
    Field { name: "name", kind: .Text },
] }
let book = Model { table: "book", fields: [
    Field { name: "title", kind: .Text },
    Field { name: "author_id", kind: .Foreign("author"), nullable: true },
] }
let catalog = [
    DbRelation.forward(book, "author", "author_id", author)?,
    DbRelation.reverse(author, "books", book, "author_id")?,
]
let base = book.objects()
base.filter("title", .StartsWith, "A")
base.limit(25)
let plan = base.joined(catalog).select_related(["author"]).order_by(["author__name", "title"])?
let result = plan.fetch(mut db)?
for row in result.rows {
    if result.related(row, "author")? is .Some(person) {
        let name = person.value("name")?
    }
}
```

`fetch` needs `std.sys.Fs` and can fail with `bsqlite.Error` or `JoinError.Invalid(message)`. Plan validation rejects unknown names, scalar traversals, ambiguous catalog entries and collection-valued joins. `statement()` compiles the SQL and reports the bound argument count without running a query or interpolating parameter values. `count(mut db)` counts the sliced result.

## Choosing paths

- `select_related(["author__country", "publisher__country"])` loads both branches. A shared prefix uses a single alias. Two different paths to the same table use separate aliases.
- Repeating `select_related([...])` extends an explicit selection. `clear_related()` removes it. Calling `select_related()` without arguments replaces it with registered non-null forward relations up to five levels deep. Explicit paths can go deeper. SQLite allows at most 63 joined targets plus the root table.
- `matching("author", Q.compare("name", .IStartsWith, "jo"))` requires a visible matching author. Its ancestors become inner joins. `matching(path, Q.empty())` requires a visible target even without a field condition.
- `DbRelation.scoped(condition)` restricts the target of an edge. A nullable or restricted branch initially uses an outer join. Its descendants remain optional unless a match is required. Scope predicates govern eager selection, projection, lazy reads and reverse queries. Use a scoped root queryset as well. A relation scope cannot hide foreign key IDs already present on a visible root.
- `order_by(["-author__name", "title"])` replaces ordering. `order_related("author", "name", true)` appends a related ordering term. A root ID tie-breaker keeps slices stable. The plan applies filters and ordering before the root limit and offset.

For a reverse one-to-one path, set `unique: true` on the child's foreign key and register `DbRelation.reverse`. To load collections use `prefetch_related` or retrieve a reverse foreign-key queryset with `rows.children(parent, "books")?`. The original shallow `QuerySet.select_related(mut db, column, parent)` and `InstancePlan` APIs remain available.

## Cache and lazy reads

`JoinedRows.rows` contains `FetchedRow` snapshots. `get()` requires exactly one root and can fail with `MatchError.NotFound` or `MatchError.Multiple`. Pass rows from the same result to the traversal methods.

- `related(owner, path)` reads the cache without I/O. It returns `.None` for a missing forward target, raises `MatchError.NotFound` for a missing reverse one-to-one target, and raises `bsqlite.Error.Usage` for an unloaded edge. `one(owner, path)` also requires a forward target to exist.
- `resolve(mut db, owner, path)` loads uncached links on demand, remembering both hits and misses by relation and owner ID. A loaded one-to-one target fills the inverse cache only when that inverse has no scope. An ordinary foreign key never fills a reverse collection.
- `cached(owner, name)` checks an immediate link. `query_count()` and `statements` trace the initial fetch, lazy reads and `first_child`. Queries executed separately, including `children` querysets, have their own execution context.

Lazy reads can observe changes made after the initial fetch. Use an appropriate transaction for a consistent multi-query snapshot. Discard the result after modifying related rows.

## Projections

`plan.project(["title", "author__name"])?.select(mut db)?` returns a typed SQLite row set. `values(mut db)` converts it to strings and `flat(mut db)` requires one selected column. These convenience views convert SQL NULL to an empty string. Use `select` or `FetchedRow.get` when the distinction matters. Projection removes eager-only joins. `extra("next_id", F.field("id").calc(.Add, F.number(1)))` adds a typed root expression usable in ordering and projection. For full rows read it using `extra_value(row_index, "next_id")`.

This API supports SQLite integer-key models, forward FKs and unique reverse FKs. It does not implement inheritance, generic relations, custom primary keys, deferred joined fields, arbitrary cross-branch OR predicates, or collection fan-out. `matching` combines separate path predicates with AND. Use one `Q` tree for OR conditions on a single target.

Run `blood test --frozen --engine native db_eager*tests.blood` in the framework package for the direct Django 5.2.20 ports and native regressions.
