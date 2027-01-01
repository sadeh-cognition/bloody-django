# Anonymous server-side sessions

The [session API](../framework/session.blood) keeps per-visitor state in SQLite. A visitor receives a random identifier in a cookie. Values stay on the server. These sessions have no user or permission attached. Applications can use them alongside the [authenticated sessions](permissions.md) that power member accounts and the admin.

For small, non-sensitive preferences, see the optional [signed cookie store](signing.md#cookies-and-client-held-sessions). It has a separate cookie format and no server-side revocation.

## Installation

Add `briar.session_model()` to the next complete migration snapshot and apply it. The model creates a separate `briar_session` table. The default cookie name is also `briar_session`. Reserve `sessionid` for authentication when using both systems.

Open the session at the start of the view and pass its response through `finish` once. The example assumes a POST route protected by the application's CSRF checks. The incoming request determines whether the cookie needs the Secure flag.

```blood
pub fn remember_language(req: briar.WebRequest, mut db: bsqlite.Database) -> http.Response
    needs { std.sys.Fs, std.sys.Random, std.sys.Clock } fails { bsqlite.Error } {
    let session = briar.Session.from_request(req, mut db)?
    let language = req.post.get("language") ?? ""
    if language != "en" && language != "fr" { return http.Response.status(400) }
    session.set("language", .Text(language.clone()))
    session.set_expiry(.Seconds(3600))
    session.finish(mut db, briar.redirect_to("/"))?
}
```

In another view, use `session.get("language")` and match `.Some(.Text(value))`. Finish read-only responses too, so that caches receive `Vary: Cookie`. The [TestClient example](../framework/session_middleware_tests.blood) exercises two visitors, reloads across requests, a failed response, rotation and deletion.

## Data and persistence

- `set`, `update`, `get`, `has_key`, `setdefault`, `pop`, `keys`, `values` and `items` operate on a request-local copy. Entries preserve insertion order. `accessed` and `modified` track reads and writes. Missing keys return `.None` from `get` and raise `std.NotFound` from `pop` without a fallback.
- Values include `.Text`, `.Integer`, `.Boolean`, `.Null` and `.Json`. For a type with `@derive(std.Json)`, use `set_json("cart", cart)` and `get_json<Cart>("cart")`. A missing key, incompatible type or invalid JSON returns `.None`. The encoded session is limited to 1 MiB.
- `Session.open(mut db, key, options)?` reads a live row if one exists. Unrecognized and expired identifiers never create records on read. New rows always use a server-generated key. `Session.new()` starts empty, and `session.save(mut db)?` persists changes explicitly when no HTTP response is involved.
- `clear()` removes cached data and custom expiry but keeps the key. `flush(mut db)?` deletes the row and forgets the key. `cycle_key(mut db)?` rotates the key while preserving values. Both operations take effect immediately. Finish the HTTP response to update or delete the browser cookie.
- Pending changes are skipped on 5xx responses. A concurrent delete, rotation or expiry causes an update to fail with `bsqlite.Error.NotFound`. Discard that request's state. Ordinary concurrent updates to a still-live row use the last successful write.

## Expiry and cookies

`SessionOptions` defaults to a two-week lifetime, path `/`, HttpOnly and SameSite=Lax. Pass options as the last argument to `from_request` or `open` to change `age`, `browser_close`, `name`, `path`, `domain`, `http_only`, `secure`, `same_site` or `save_every_request`. SameSite=None requires Secure.

`set_expiry(.Seconds(n))` sets an idle lifetime in seconds. Zero requests a browser-session cookie while keeping the server's default timeout. `.At(timestamp)` fixes an absolute Unix deadline. `.Default` restores the configured lifetime. Call `clear_expired_sessions(mut db)?` periodically to remove expired rows. It returns the number deleted.

## Cache-only sessions

Use one dedicated [local cache](cache.md) instance across requests. Treat a cache miss, eviction or restart as the loss of the visitor's session. Separate worker processes cannot see each other's entries. Use this backend for disposable anonymous state in one process. Keep authenticated accounts on the database-backed store.

```blood
let store = briar.LocMemCache.new(500,3,"anonymous")
let session = briar.Session.new()
session.set("colour",.Text("blue"))
session.save_cached(mut store)?
let next = briar.Session.open_cached(mut store,session.key())?
assert next.get("colour") == .Some(.Text("blue"))
next.cycle_cached(mut store)?
next.flush_cached(mut store)
```

For HTTP use `Session.from_cache_request(req,mut store)?` and `session.finish_cached(mut store,move response)?`. A stale write after eviction, logout or rotation fails. A disabled cache cannot persist sessions. Server errors do not save pending changes. Synchronize shared access to the cache. Overlapping transactions that write the same live session still use the last saved value.

The SQLite and cache backends load eagerly. Their persistence envelope is private to the server and has no signature. Never decode client-provided strings as session data. See [Session tasks, storage and maintenance](session-tasks.md) for deferred loads, scoped worker tasks, custom stores and expiration cleanup.

Run `blood test --frozen --engine native session*_tests.blood` from `framework/`.

## File sessions

Create a private directory owned by the application before calling `SessionFiles.new(root,prefix)?`. Keep it outside the upload and static roots. The directory must support local file locking, exclusive creation and atomic replacement. Other writers must use the same lock. Do not share it with untrusted writers. Provide `FileSessions(store.clone())` to use the session storage and cleanup commands. The prefix defaults to `sessionid`. Keys have exactly 32 characters. Records have a 1 MiB limit. Cleanup ignores other filenames and unrecognized records. A corrupt record requested directly causes a storage error. This format is private to Briar.

## Database sessions with a cache index

Provide `LocalSessionIndex("default")` and construct `IndexedSessions.new(database)?` inside the provider. Use the same alias throughout and reuse the provider to share the cache. SQLite owns the data and expiration checks. Only positive existence hints are cached. An `exists` result can be stale and must never authorize a request. Call `open` to read valid state. Handle the optional `SessionCacheFailure` returned from `save` or `asave` by recording its category, level, message and cause. The database commit has already succeeded. A cache miss reads from SQLite. `flush` removes the record and invalidates the hint.

Signed cookies can also use `aload_at` and `asave_at` in worker tasks. The latter produces a headers-only response with the supplied status. Renewal cannot revoke previous tokens. The five empty save, cycle and expiration overrides in Django's cookie tests are exercised here with signed round trips and expiry checks.
