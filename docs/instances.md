# Loading and saving SQLite model instances

`DbInstance` is a mutable row backed by a [Model](database.md). Use it when some fields should load on demand or a caller needs to change and save a subset of a record. SQL NULL is `.None`. A deferred field is absent from memory until loaded or assigned. Integer and foreign-key values use the same string conversion as the basic model API.

## Create and edit

This example assumes the SQLite connection `db` is open.

```blood
let author = Model { table: "Author", fields: [
    Field { name: "name", kind: .Text }, Field { name: "bio", kind: .Text, nullable: true },
] }
let book = Model { table: "Book", fields: [
    Field { name: "title", kind: .Text },
    Field { name: "author_id", kind: .Foreign("Author") },
    Field { name: "pages", kind: .Integer },
] }
author.create(mut db)?
book.create(mut db)?
let writer = author.create_instance(mut db, [("name", "Lena")])?
let author_id = writer.pk() ?? fail bsqlite.Error.Usage
let draft = book.instance([("title", "Lake atlas"), ("author", "$author_id"), ("pages", "120")])?
draft.save(mut db)?
let key = draft.pk() ?? fail bsqlite.Error.Usage
```

`instance` creates an unsaved value and performs no database I/O. It accepts named values, an optional positional list in primary-key and declaration order, and a list of explicit NULL fields. Passing a positional and named argument for the same field fails. Omitted fields use declared defaults. Non-null text fields without a default start empty. Missing mandatory integers or foreign keys must be supplied before insertion. `create_instance` inserts immediately.

```blood
let scoped = book.objects()
scoped.filter("author_id", .Eq, "$author_id")
let edge = DbRelation.forward(book, "author", "author_id", author)?
let plan = scoped.load_plan([edge.clone()])?
let item = plan.only(["title", "author__name"])?.select_related(["author"])?.by_pk(mut db, key)?
let related = item.related(mut db, "author")? ?? fail bsqlite.Error.Usage
let author_name = related.load(mut db, "name")?
item.assign("title", "Revised lake atlas")?
item.save_fields(mut db, ["title"])?
let pages = item.load(mut db, "pages")?
```

`save_fields` writes exactly the named fields and fetches any explicitly requested missing values first. An empty list skips the write. `save` inserts a new instance or updates the concrete fields present in memory. An assignment to a deferred field makes it eligible for a subsequent save. `set_null` sets SQL NULL. `forget` discards a cached field so its next access fetches a fresh value.

For loaded rows, `save` uses all loaded fields, including unchanged ones. Prefer `save_fields` for narrow edits where another writer may have changed other columns. Updates and deletes check the primary key and original scope inside the SQL statement. A row deleted or moved outside the scope raises `InstanceError.NotFound` on update. A successful `delete` clears the instance key. Treat that object as unsaved afterward.

## Loading rules

- Build the initial `QuerySet` with any access restrictions **before calling `load_plan`**. This base scope also controls later lazy reads, refreshes, writes and deletes. Conditions added with `InstancePlan.filter` and `date_part` narrow the initial results only. The `date_part` helper accepts local ISO dates and timestamps and uses Sunday as weekday 1.
- `only` replaces the immediate selection and `defer_fields` accumulates exclusions. `load_all` clears both. The primary key always loads. `for_parent` pins the known foreign key in a reverse lookup. `values` returns a [summary query](aggregates.md) with its own selection.
- `first` returns an option. `get` and `by_pk` require one row. They distinguish no match from multiple matches and cap duplicate detection at 21 rows. `same_record` compares model metadata and non-null primary keys. `queries` counts reads and writes for this instance. A shared fetch counts as one read for each root row it produced.
- Register one-hop relations in `load_plan`. `select_related` joins explicit forward or reverse unique relationships. With no arguments it joins registered, required forward keys. Each relation can have its own `scoped` predicate. `related` caches a hit or miss on the parent and returns an independent snapshot. Mutating a returned row does not replace the parent’s cached copy. Use [prefetch](prefetch.md) for collections.
- `refresh` re-reads currently loaded model fields and clears relationship caches. `refresh_fields` re-reads just the named fields. `refresh_via` uses an additional plan for projection or eager loading while retaining the original row scope. `fetch_deferred_together` loads all deferred fields on the first miss.

## Boundaries and verification

This API uses integer primary keys and the standard model field kinds. It does not implement Python inheritance, proxy model classes, save signals, asynchronous methods or automatic nested traversal. Explicit keys on new instances use insert semantics. Writes go through the supplied SQLite connection. Application code remains responsible for authorization and transaction boundaries.

Run `blood test --frozen --engine native db_instance_*_tests.blood` from the framework directory. The tests cover Django 5.2.20 cases in `basic`, `defer`, `defer_regress` and `update_only_fields`. Separate regressions check changed row scope, scoped eager and lazy reads, NULL caching, empty updates and stale snapshots.

