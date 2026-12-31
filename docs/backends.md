# Configurable authentication and permissions

Use an `AuthBackends` instance when an application needs multiple authentication mechanisms, object permissions or an explicit veto. The Polls example still uses the original database functions.

## Installation

Create an application migration with the existing authentication tables and `backend_session_model()`. Keep the backend names stable and unique. They identify the service that authenticated a session. Include the same definitions in every worker.

```blood
let models = briar.auth_models()
models.push(briar.backend_session_model())
let schema = briar.Migration { version: 1, models }
briar.db_migrate(mut db,[schema],1)?
let chain = briar.AuthBackends.new([briar.AuthBackend.database()])?
```

This example starts with an empty database. In an existing application, append a new version containing the full updated model set. The extra table binds each session to a backend and is deleted with the session. Use `chain.login(mut db,username,password,old_key)?` after the request passes the site's CSRF checks. On success, store the returned key in the session cookie. Use `chain.resume(mut db,key)?` on every subsequent request. It returns no identity for expired sessions, deactivated accounts or backends absent from the current configuration.

Use the same backend chain throughout that application. The original `session_user` API has no backend selection logic. Never substitute it for `resume` or fall back to it after a failed lookup. Use a separate cookie name and database from other sites.

## Backend order

`AuthBackend.database()` uses the existing database password verifier. An application can register additional trusted code with `AuthBackend { name: ..., verify: ... }`. The callback receives the submitted username and credential. It should never log the credential. Return `.Abstain` to let the next backend try, `.Reject` to stop, or `.Accept(local_username)` after successful verification. Every successful identity must map to an existing active local account. Callbacks are synchronous and pure. External identity-provider protocols are outside this API.

Use `identify_with_signal` when a failure needs to notify a typed listener. The event contains the supplied username and a fixed mask. After a successful identification, a trusted caller can call `chain.start(mut db,identity.user,previous,.Some(identity.backend.clone()))?`. This lower-level method assumes credentials were already verified. Never construct its user or backend arguments from client fields. A failed session binding rolls back the rotation. Rotation carries over application session data only when the previous key is still valid for the same active user and backend. Switching accounts or backends starts with empty data.

## Permission callbacks

The `check`, `module` and `list` callbacks receive a current local user, group names, an optional object identifier and permission scope. An `Allow` or `Deny` decision stops the search. An `Abstain` decision continues. Active database superusers pass before custom checks. Put vetoes before grants and explicitly handle anonymous and inactive principals. Only use object identifiers obtained from a trusted lookup with appropriate tenant filtering.

The `permissions` method combines direct and group grants without duplicates. The optional `list_all` callback overrides this combination for one backend. Use `has_perm`, `has_perms` and `has_module_perms` for enforcement. A union of grants cannot represent an explicit veto.

[Native examples](../framework/auth_backend_tests.blood) exercise precedence, object-specific grants, opt-in anonymous permissions, deactivation, logout, rollback and changing the configured backends. They use synthetic test policies. A deployment needs its own review of credential handling, session lifetime and authorization rules.
