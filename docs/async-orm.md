# Task-based model and queryset operations

`AsyncDatabase` points to an existing, migrated SQLite file. Each database operation starts a scoped Blood task, opens and closes its own connection there, and joins before returning its result. The application supplies `std.tasks.Tasks`, `std.sys.Fs`, `std.sys.Random` and `std.sys.Clock`. No connection, transaction or mutable instance crosses the task boundary.

```blood
priv fn fetch_articles(path: str, article: Model)
    -> Vec<DbInstance> needs { std.tasks.Tasks, std.sys.Fs, std.sys.Random, std.sys.Clock }
    fails { bsqlite.Error, CalendarError, AsyncOrmError } {
    let store = AsyncDatabase.new(path)?
    let recent = article.async_objects(store).filter("published",.Eq,"1").order_by(["-id"])?
    recent.alist()?
}
```

The adapter accepts a `Model` or an existing `QuerySet` via `query.as_async(store)`. `filter()` and `order_by()` return new queries. The task provider controls scheduling. Calls join their own jobs, so statements issued consecutively run sequentially. In-memory databases are rejected because each job needs an independent connection to the same data. An enclosing transaction on another connection cannot include these jobs.

## Reads and writes

- `aget()` requires one match. It reports `AsyncOrmError.Missing` and `.Multiple` separately. `afirst()` and `alast()` return options. `aearliest(field)` and `alatest(field)` accept a leading minus to reverse direction.
- `alist()` evaluates and caches instance snapshots. `acount()`, `aexists()` and `acontains()` reuse an evaluated snapshot. `all()` creates a fresh query. Updates and deletes through a query clear its cache after success. Writes through another query leave already evaluated snapshots intact.
- `ain_bulk()` returns a map by integer primary key and accepts an optional ID list. The accepted key names are `id` and `pk`. `aaggregate(alias,op,field)` returns one named aggregate using the synchronous adapter's optional string representation.
- Use `acreate()`, `aget_or_create()` and `aupdate_or_create()` for single-row creation and resolution. The latter two return the existing `ResolvedRow` type and run the ORM's lookup and write in the same worker transaction. `aupdate_or_create()` supports separate defaults on creation.
- `abulk_create()` accepts instances and returns saved snapshots with IDs. `abulk_update()` takes instances and field names, checks model identity and delegates to the existing batch writer. `aupdate()` and `adelete()` apply the query filters.
- On a `DbInstance`, call `asave(store)`, `adelete(store)` or `arefresh_from_db(store)`. Explicit refresh filtering accepts an optional synchronous query plan. Only successful operations replace the caller's object state. Use the same database file used to obtain that instance. `local_field(name)` reads materialized fields only.
- `model.araw(store,sql,parameters)` accepts trusted SELECT statements with positional `%s` placeholders and a projection of distinct model fields including `id`. Bind data separately. Omitted fields are deferred. The template substitution is limited to positional placeholders and is unsuitable for statements with placeholder-like literals or comments.

## Streaming and prefetching

```blood
let it = query.aiterator(100,[relation.clone()],[Prefetch { path: "comments", to_attr: "replies" }])
while it.anext()? is .Some(article) {
    let comments = it.related("replies")?
    // Consume this article and its comments before advancing.
}
```

An iterator loads uncached batches into `FetchedRow` snapshots and uses primary key ordering to break ties. `related()` resolves a prefetched path for the most recently yielded row. The next batch runs on another connection with a new database snapshot. Concurrent inserts, deletes or changes in ordering can shift offsets and cause rows to repeat or disappear.

The pinned Blood SQLite backend rejects EXPLAIN. The corresponding Django async query-plan test remains pending. These methods do not provide Python event-loop integration or a transaction shared by several independent jobs.
