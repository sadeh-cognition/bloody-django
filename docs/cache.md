# In-memory caching

`LocMemCache` is an application-owned, bounded store for text, signed integers, booleans, bytes, JSON text and explicit nulls. The original `LocalCache` text API remains available. Create one store per desired cache location and reuse it across requests.

```blood
provide { std.sys.Clock.Test } {
    let c = LocMemCache.new(300, 3, "polls")
    assert c.add("votes", .Integer(0), .Seconds(60))
    assert c.incr("votes", 2)? == 2
    c.set("summary", .Text("Two votes"), .Forever)
    let hits = c.get_many(["summary", "votes", "missing"])
    assert hits.len() == 2
    std.sys.Clock.TestControl.advance(std.time.seconds(60))
    assert !c.has_key("votes")
    assert c.get("summary") == .Some(.Text("Two votes"))
}
```

In an application use its `std.sys.Clock` provider. Deadlines are monotonic. The default lifetime is 300 seconds. Set `c.default_timeout = .None` to disable default expiration. Use `.Fraction(0.5)` for fractional seconds or `.Seconds(0)` to invalidate an entry. `touch` changes the deadline. Integer increments and decrements keep it.

* `get` returns `.None` on a miss and `.Some(.Null)` for a stored null. `get_or_set_with` calls its producer only on a miss and checks for a competing insert before publishing.
* `set_many` accepts key/value pairs. `get_many` returns a map of hits. `delete_many` ignores missing entries. `clear` empties the entire store across prefixes and versions.
* Versions default to one. Use `c.set("title", .Text("Draft"), .Default, .Some(2))` and `c.get("title", .Some(2))` for explicit versions. `incr_version` and `decr_version` move the value and apply the default timeout at the new key.
* The first two constructor arguments specify capacity and cull frequency. At capacity, a write evicts the least recently used fraction of entries, with a minimum of one. Frequency zero clears the store on overflow. Capacity zero disables storage.

Use `LocMemCache.dummy()` to exercise the same API with storage disabled. Reads miss, `add` succeeds without retaining a value, and counters fail with `CacheError.Missing`. The `get_or` method accepts a fallback without storing it. Call `take_key_warning()` to inspect and clear the most recent diagnostic for keys over 250 bytes or containing ASCII spaces or control characters. Local backends still accept these keys.

Each instance has independent state. Protect shared access with your application's synchronization mechanism. Entries expire on access and do not persist across restarts. Memory is bounded by entry count, so limit individual payload sizes separately. Python object pickling, implicit global named stores, distributed coordination and memcached portability warnings are unavailable.

Run `blood test --frozen --engine native cache*.blood` in the framework directory. The [Django cache cases](../framework/cache_basic_tests.blood), [versioning fixtures](../framework/cache_version_tests.blood), [eviction tests](../framework/cache_lru_tests.blood) and [boundary checks](../framework/cache_boundary_tests.blood) use Blood's deterministic test clock.
