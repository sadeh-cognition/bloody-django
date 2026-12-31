# Protecting views

Use `AccessPolicy` to apply Django-style access checks before a protected action. It accepts a trusted server-side principal, normally from `session_user` or the application's authentication backend. Use `anonymous_user()` if the request has no authenticated session. Never populate the principal from request parameters.

The following guard requires a login and two model permissions.

```blood
let policy = AccessPolicy { rules: [
    .Login,
    .Permissions(["polls_question.view","polls_question.change"]),
] }
let member = match policy.authorize(mut db,req,principal)? {
    .Redirect(reply) => return reply.clone(),
    .Granted(current) => current.clone(),
}
// Use member for the protected operation.
```

This code needs `std.sys.Fs`. Propagate `bsqlite.Error` and `AccessError` to a handler. Translate `AccessError.Denied(message)` into a 403, escaping any displayed message. Treat invalid configuration as a server error and unsafe targets as a client error. Fail closed on database errors. Authorization and subsequent application writes do not automatically share a transaction. Recheck under the writer transaction when concurrent revocation matters.

## Rules and responses

The default policy requires login. Rules run in order, and all must pass. Empty rule lists and empty permission lists are configuration errors.

* `.Login` requires a current active user. The policy refreshes account data before evaluating any rule for an authenticated principal.
* `.Permission(name)` and `.Permissions(names)` check direct and group grants against the database.
* `.Backend(chain,name,object_id)` delegates to a configured `AuthBackends` chain for an optional object. Put `.Login` first when anonymous access must be excluded.
* `.Test(callback)` accepts a trusted `fn(User) -> bool` predicate. It can allow an anonymous visitor.

For a simple synchronous view, `policy.dispatch(mut db,req,principal,view)?` calls the supplied `fn(WebRequest,User) -> http.Response` only after successful authorization. The separate `authorize` method is useful for views that need additional services.

A plain policy redirects anonymous visitors and denies authenticated users who fail a rule. `AccessPolicy.decorator(rule)` follows Django's function-decorator convention of also redirecting authenticated users. Set `raise_exception` to deny instead of redirecting. A constant `denial_message` or a `get_denial_message` callback customizes denials.

## Login redirects

The default destination is `/accounts/login/?next=...`. Set `login_url` and `redirect_parameter` in trusted configuration. Use an empty parameter name to omit the return path. The guard replaces any existing return parameter and URL-encodes the original path and raw query. A remote login requires a configured HTTPS login URL and an explicit `return_origin` such as `https://app.example.org`. Use HTTPS for both origins in deployment. Never derive either setting from untrusted headers.

The login endpoint must validate the return destination before redirecting. Omit the return parameter on sensitive pages where forwarding the query could expose credentials. This policy does not install login routes or replace CSRF checks.

From `framework/`, run `blood test --frozen --engine native auth_access_tests.blood`. The ports cover synchronous class-based checks and decorator behavior. Python coroutine introspection, inheritance and monkey-patching are outside the API.
