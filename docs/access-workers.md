# Authentication workers, events and template context

## Running permission checks on workers

An `AccessWorkers` object accepts a trusted path to a migrated SQLite database, an ordered list of authentication backends and an optional permission catalog. Each operation opens and closes its own connection inside a scoped task. Use a file-backed database, commit changes before checking them and run under a task provider such as `std.tasks.PoolTasks`.

```blood
let workers = AccessWorkers { path: database_path.clone() }
let result = workers.aauthenticate(username,password)?
if result is .Some(identity) {
    let allowed = workers.ahas_perms(identity.user,["blog.view_post","blog.change_post"])?
    // Enforce the result before exposing the action or its data.
}
```

Use `aget_user_permissions`, `aget_group_permissions` or `aget_all_permissions` to enumerate grants. With the optional catalog installed, an active superuser sees all registered model permissions, including unassigned ones. `ahas_module_perms` tests an application label. Pass an object identifier to `ahas_perm` for custom object-aware backends. The standard model backend has no object-specific grants. The dynamic `ahas_perms_value` and synchronous `AuthBackends.has_perms_value` reject a single string where a collection is required.

The worker reads a consistent snapshot of the account, group names and model grants. Custom callback functions run on the caller in configured order after the snapshot is loaded. Authentication similarly delegates the database work to workers and keeps application callbacks on the caller. A custom backend rejection stops the search. Use `aauthenticate_with_signal` when you need the redacted failure notification. `IdentityLookup.aauthenticate` supports a separate configured account table with its own username and activation columns. Its identities remain distinct from built-in session users.

## Listening to sign-in and sign-out events

```blood
let chain = AuthBackends.new([AuthBackend.database()])?
let session = AccessSession { chain: chain.clone() }
let info = AccessRequest.from_request(request)
let signed_in = session.login(mut db,username,password,.Some(info))?
```

The caller owns one `AccessSession` per request. Supply the existing session key when resuming an existing session. Apply the gateway's HTTPS, CSRF, method, host and rate-limit checks first. On success use the rotated key in the session cookie through the normal response machinery. The lower-level `attach` operation expects an identity that has already been authenticated by trusted code. It rejects inactive accounts. Use `logout` to revoke the current session, then clear the cookie. Logging out an anonymous visitor still emits an event.

Register receivers with `session.signals.logged_in.connect`, `logged_out.connect` and `login_failed.connect`. A receiver takes `(mut AccessNotes, str, AccessEvent)` and returns `Result<str,str>`. The state is local to the session instance. A failed authentication includes a masked credential record. Optional request metadata contains only the method and path, so avoid putting sensitive information into paths or logs. Receivers use robust dispatch and cannot veto an authentication decision.

For last-login timestamps replace the default account model with `login_tracking_model()` before initial migration or migrate the existing table to add its nullable integer column. Create the event set with `AccessSignals.new(login_tracking_model())`. Its built-in receiver updates only the timestamp, using seconds since the Unix epoch. A session is revoked if this update fails.

## Exposing account data to templates

```blood
let context = AuthContext.from_request(chain,request)
let source = "{% if perms.blog.change_post %}Edit as {{ user.username }}{% endif %}"
let html = context.render(mut db,source)?
```

The context caches the session identity for one request. It scans variable and block expressions in the supplied source for direct references to `user` and `perms` and binds only the requested names. A template with no references leaves the session untouched. Both `perms.blog.change_post` and `'blog.change_post' in perms` work. Template lookup checks the backend chain for each distinct name, with a limit of 256 names per binding. `PermWrapper` also provides direct permission and module checks outside templates.

This adapter resolves references before evaluating branches. It can read a session for an inactive branch. It does not recursively discover references inside included or inherited templates, or dynamically construct permission paths from loop variables. Bind required sources explicitly with `AuthContext.bind` in those cases. Use a fresh context when the identity changes. Always check actual permission requirements before mutating data.
