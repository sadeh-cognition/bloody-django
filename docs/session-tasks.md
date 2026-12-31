# Session tasks, storage and maintenance

These APIs extend [anonymous sessions](sessions.md). They use the existing server-side format, random key generator and SQLite model. They do not authenticate users or change the member and admin session flows.

## Run work in a scoped task

`SessionDatabase` holds a trusted application path to a migrated SQLite database containing `session_model()`. Each scheduled database call opens and closes its own connection on the worker. Use a file path. In-memory databases would give each connection different state.

```blood
provide { std.sys.Host, std.tasks.Tasks = std.tasks.PoolTasks } {
    let store = SessionDatabase.new("website.db")?
    let s = store.aopen(incoming_key)?
    let language = s.aget("language",.Some(.Text("en")))
    s.aset("language",.Text("fr"))
    s.asave(store)?
    let refreshed = store.aopen(s.key())?
    assert refreshed.aget("language") == .Some(.Text("fr"))
}
```

`incoming_key` is an `Option<str>`. The `a` methods start and join a child task under the supplied `std.tasks.Tasks` provider. Each call waits for completion. Independent operations can run under separate parent tasks. Database work still uses blocking SQLite on the worker. For a request that already owns a connection or a transaction, use the synchronous API to stay within it.

A task uses a copy of the session and publishes changes back to the caller. Keep the synchronous accessors for frequent small in-memory reads, where scheduling and copying can cost more than the lookup. The task methods cover scalar and collection operations, test cookies, relative and absolute expiry, key rotation, deletion and flushing.

- `s.asave(store,true)?` requires a new session. Saving an expired, deleted or rotated session fails with `bsqlite.Error.NotFound`.
- `s.aload(store)?` reloads the record and discards local changes.
- `s.acycle_key(store)?` rotates the key. `s.aflush(store)?` deletes the record and clears the local copy. `store.adelete(key)?` only deletes the row. Other copies become stale.
- `store.aexists(key)?` tests physical row existence. `store.acount()?` includes expired rows. `store.aclear_expired()?` removes them.
- To skip a read until a view needs session data, construct `DeferredSession.new(incoming_key)`. `loaded()` starts false. `load(mut db)?` and `aload(store)?` populate the handle's cache. `cycle_key(mut db)?` and `acycle_key(store)?` load first if needed. The returned `Session` is a value copy. Keep using that copy once you start editing it.

A scheduled save does not set an HTTP cookie. Use the existing response middleware to send a new or rotated identifier. `s.finish_request(mut db,move response)?` is a small adapter around `finish` that reports a concurrent logout as `SessionInterrupted`. Discard the stale request and handle the interruption without retrying its writes.

## Share a local session cache

A process can own `std.sync.Mutex.new<LocMemCache>(LocMemCache.new())` and pass it by reference to `Session.aopen_cached`, `s.asave_cached`, `s.acycle_cached` and `s.aflush_cached`. The mutex serializes each complete operation, including key rotation. Retain the same cache for all participating tasks. Release it with `std.sync.Mutex.into_inner(move store)` after all tasks have joined. Separate processes do not see these entries. Eviction or process restart loses this state.

## Configure a storage provider

`SessionStorage` accepts typed `SessionAction` requests and returns `SessionOutcome` or `SessionStorageError`. Use `SessionStorage.run(action)` for an inline operation or `schedule_session(action)` for a worker. `DatabaseSessions` is the file-backed provider. `SessionBase` supplies explicit unsupported-operation failures. A custom provider can delegate unsupported actions to `unsupported_session_action`. The provider owns the details of persistence, including expiry and stale-write handling.

Register `clearsessions` with the existing [management command registry](../framework/management.blood) and use the database-aware runner.

```blood
let store = SessionDatabase.new("website.db")?
let registry = CommandRegistry.new("1")
registry.install(session_command_app())?
provide { DatabaseSessions(move store) } {
    let result = run_clear_sessions(registry)?
    assert result.code == 0
}
```

The runner uses the registry to parse and validate arguments and the selected service to clear expired sessions. A provider without this operation yields a command error. The application must wire the runner into its own command dispatch.

## Query sessions by account metadata

When an application needs an account index, use `indexed_session_model()` in place of `session_model()` in a fresh migration snapshot. Existing databases need a new migration adding a nullable integer `account_id` column. Run `ensure_session_index(mut db)?` after applying the schema. Both variants use `briar_session`. Never install both declarations in one snapshot.

```blood
let store = IndexedSessionStore {}
let visit = store.fresh()
visit.set("_auth_user_id",.Integer(42))
store.save(mut db,mut visit)?
assert store.active_count(mut db,42)? == 1
store.cycle_key(mut db,mut visit)?
let removed = store.revoke(mut db,42)?
```

The indexed store defaults to one day. Customize `options` and `account_key` at construction. `open` reads the normal session payload. `save` and `cycle_key` update the projection and payload in one transaction. A missing, nonnumeric or null value clears the projection. `active_count` excludes expired rows. `revoke` deletes all rows for the supplied account number.

**Treat account IDs as metadata only.** An application must verify account identity and authorization separately before trusting the association or revoking records. Keep all writes to indexed sessions on this store. Direct `Session.save`, scheduled database saves and response middleware that writes pending changes do not maintain the projection. Existing rows need backfilling before relying on account-wide maintenance. The raw key returned by `StoredSession.display()` is sensitive. Never log it.

## Signed server-side snapshots

`SessionArchive.new(key,options,fallbacks)?` uses Briar’s [timestamp signing service](signing.md) and a separate signing purpose. Provide `PasswordEngine`, `SignatureProvider` and `std.sys.Clock`. `archive.encode(s)?` produces a signed record containing the values and an absolute deadline capped by the archive lifetime. `archive.decode(token,mut notices)?` verifies the signature and expiry and restores an anonymous value copy without the source session ID. Keep the snapshot on the server. It is readable and replayable until its deadline. Never use it to prove login or restore revoked authorization.

Invalid signatures produce an empty session and a static `SessionNotice`. Expired records and malformed verified payloads return an empty session. Forward diagnostic records to your application's logging system without including the token, user data or secrets. Provider failures propagate.

## Verification

Run the following from `framework/`.

```bash
blood check --frozen --all-errors session*.blood
blood test --frozen --engine native session*_tests.blood signed_sessions_tests.blood
blood lint --frozen session*.blood
```

The task ports of Django's `sessions_tests` exercise actual pool jobs and temporary SQLite databases. The unsupported backend tests exercise the base provider through the same action interface as the database implementation. The scope excludes a filesystem backend, a combined database/cache backend and direct interoperability with Django's Python session wire formats.
