# Trusted remote-user authentication

`RemoteUserMiddleware` is an opt-in adapter for applications behind an
authenticating server. The server must authenticate every asserted
principal and pass its canonical identity separately from the request.
Never derive `TrustedRemote` from untrusted HTTP headers, cookies, query
strings or form data. The adapter does not read identity headers. It does
not verify a proxy, token or upstream identity provider.

Install `auth_models()`, `backend_session_model()`,
`auth_user_profile_model()` and `remote_profile_model()` in the same
database. Use `RemoteUserMiddleware.new(.Some(handler))` with a handler
accepting a `WebRequest` and `RemoteContext` and returning an
`http.Response`. The context contains the authenticated request identity
and profile. Return the middleware's response, including all Set-Cookie
fields. Route every endpoint that can use these sessions through the same
identity policy. Never expose a raw session key or profile in logs.

- Call `process(mut db, req, assertion, settings)` synchronously or
  `aprocess(store, req, assertion, settings)` with a migrated file-backed
  `SessionDatabase`. The latter runs database work on a scoped task with
  a dedicated connection. Both use a transaction for profile changes,
  provisioning, session rotation and backend binding.
- Pass `.None` if no upstream identity is present. By default, loss of a
  remote identity revokes that remote session. An ordinary password login
  survives. Enable `persistent` only if a remote session should remain
  usable on subsequent requests without an assertion.
- User creation is off by default. When `create_unknown` is enabled,
  new users receive no privileges and an unusable password. Existing
  accounts retain their database roles. Inactive users are always denied.
  Optional `clean_username` and `configure_user` hooks run as trusted
  application code on the synchronous path. The task path rejects these
  callbacks because function values cannot cross worker boundaries.
  Map external names uniquely. A collision with an
  existing name authenticates that local account, including its privileges.
- The profile stores a remote-login timestamp in Unix seconds, a last name
  and an address book email. Profile email is independent of verified
  password recovery addresses. A request reusing the same active remote
  session does not repeat provisioning or advance the timestamp.
- The middleware uses the original CSRF cookie to validate a request
  even if a login rotates the outgoing token. Supply a validated host,
  transport settings and parsed POST fields. Avoid a second layer that
  overwrites rotated cookies.

This adapter does not implement Python subclass deprecation warnings or
the optional Django backend that authenticates inactive users.
