# Page caching and shared SQLite values

## Cache a public view

Create a `PageCache` once per store. The example uses a mutex so different requests handled by a single site instance can reuse entries. The lock covers only a lookup or insertion. Slow views run outside it, so concurrent misses may recompute a page. Each worker that creates its own site instance has a separate cache.

```blood
priv fn report_cache() -> std.sync.Mutex<PageCache> {
    std.sync.Mutex.new<PageCache>(PageCache.new())
}

priv layer Reports: Site needs { std.sys.Clock } {
    let state: std.sync.Mutex<PageCache> = report_cache()

    fn patterns() -> Vec<Route> { [route("report","/summary/",[.Get])] }

    fn respond(req: WebRequest) -> http.Response {
        let policy = PagePolicy { key_prefix: "reports-v2", timeout: 60 }
        let hit = state.with(|mut store: PageCache| -> Option<http.Response> {
            store.fetch(req,policy)
        })
        if hit is .Some(reply) { return reply.clone() }
        let response = http.Response.ok("Public summary")
        state.with(|mut store: PageCache| -> http.Response {
            store.store(req,response.clone(),policy)
        })
    }
}
```

Use the same policy for both halves of a request. `dispatch` combines these steps for a pure view function. If you also use login or permission middleware, complete the access checks before a cache lookup. Use only anonymous, public routes. Keep forms, per-request secrets, user-specific pages and any response whose visibility depends on the client out of this store. An entry cannot detect a change of authorization or variation rules in a later version of the view. Change the prefix or clear the cache when those rules or underlying content change.

* The default limits are 128 entries and 16 MiB of estimated response data. `PageCache.new(capacity, byte_limit)` changes these limits. Expired entries are ignored on reads and reclaimed on insertion. Space pressure discards the oldest insertions. The byte estimate excludes allocator overhead and temporary copies.
* The key covers the URL, host, scheme, route, prefix, language and configured time zone. `Vary` adds request header values, including repeated fields. A HEAD request can hit a cached GET. HEAD-only entries never serve a GET. `PagePolicy.key_for` and `PageCache.get_cache_key` expose local diagnostic keys. These keys are specific to Briar.
* Requests with credentials, cookies, bodies, ranges, conditional headers or explicit cache bypass directives skip the cache. Responses with `Set-Cookie`, `Vary: *`, `private`, `no-cache` or `no-store` are never stored. Only buffered status 200 replies are inserted. A 304 can receive caching headers.
* The lifetime comes from `page_timeout`, then response `max-age`, then `timeout` (600 seconds by default). A per-view timeout can deliberately differ from the smaller lifetime advertised to downstream clients. Hits carry `Age`. The monotonic clock determines freshness and the wall clock sets `Expires`. Use `patch_cache_control` and `get_max_age` to manipulate response directives.

## Share values across processes

`DatabaseCache` uses a dedicated table on the caller's SQLite connection. Install it once during setup. Setting the second argument of `install` to true returns a dry-run SQL string. Repeated installation inspects the existing columns.

```blood
let store = DatabaseCache.new("summary cache","reports")?
let _ = store.install(mut db)?
let _ = store.add(mut db,"views",.Integer(0),.Seconds(3600))?
let count = store.incr(mut db,"views")?
assert count > 0
```

The connection stays with the caller. `set_many`, `add`, `get_or_set` and counter adjustments use an immediate transaction or a savepoint inside an existing transaction. A rollback of the caller's transaction also rolls back the cache writes. Reads may remove expired rows, so use a writable connection. A cache miss returns `.None` and an explicitly cached null returns `.Some(.Null)`. Versions, prefixes and [typed cache values](cache.md) work like the local store. The encoding is specific to Briar. Expiration uses UTC wall time, so clock adjustments affect shared entries.

Batch reads and deletes split keys into groups of 500. `touch` and integer updates require a live key. Increment and decrement preserve the previous deadline. The default maximum encoded value size is 1 MiB. `record_sql` enables a trace of up to 1,024 cache statements with placeholders. `take_queries()` drains it.

The default culling threshold is 300 entries. Before a write, a table exceeding this threshold loses expired entries and, if still over capacity, the first fraction of keys in sort order. The default fraction is one third. A cull frequency of zero clears the table on overflow. Both culling and `clear` apply across all versions and prefixes sharing a table. Use separate tables when the data needs independent eviction.

The [page cache tests](../framework/cache_page_tests.blood) exercise real gateway requests. The [database cache tests](../framework/cache_database_tests.blood) cover query counts, typed round trips, expiration, nested rollback and reopening a database.
