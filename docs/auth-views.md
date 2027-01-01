# Authentication views

Use `auth_view_routes()` to install database-backed login, logout and password change views. These views require the tables in `auth_models()`. The existing Polls member site uses its own account routes and remains unchanged.

```blood
let views = AuthViews {
    site_name: "Notebook",
    redirect_authenticated: true,
    login_redirect: .Path("/notes/"),
    logout_redirect: .Named("login"),
}
let result = views.dispatch(req,mut db,patterns)?
return result.response
```

Dispatch from a trusted Site handler after Gateway validation. Pass the application's route list when reversing names outside the four built-in routes. Configure HTTPS and enforce a trusted host policy. Login is a public exception for [login middleware](auth-middleware.md). The other routes can remain private. Add [password reset](auth-recovery.md) separately, including its own public rules and recovery worker.

## Request handling

* `login` presents a CSRF-protected form on GET and authenticates a database account on POST. To supply a custom login form, set `login_form` to a factory taking a WebRequest. The login rechecks the verified password hash and account status in the transaction that creates the session. It rotates session and CSRF keys even on repeated logins.
* `logout` accepts POST only, clears the current session cookie and removes the server-side record. Without a redirect it renders a signed-out page. `logout_then_login` targets the configured login instead.
* `password_change` requires a current session and correct old password. The final transaction checks the session and password again, changes the credential, revokes old sessions and creates a replacement. Password hooks run after commit. New passwords default to 12 or more characters and 12–4096 bytes. Set `form_options` to configure the [password limits and validators](auth-forms.md#password-limits) for these views.
* `password_change_done` requires a valid session. Both change routes send anonymous visitors to the configured login URL with their original path and query.

Each result includes a response, the validated site authority, a display name and the chosen redirect parameter. Form pages expose the bound form for application rendering. Keep request data and forms out of logs. This adapter does not supply a custom user schema, password hash migration or network rate limiting.

## Redirects

A submitted redirect field overrides the query parameter, which defaults to `next`. Client targets must be relative or match the current authority or an explicitly configured entry in `success_hosts`. An HTTPS request rejects insecure and protocol-relative remote targets. Unsafe input falls back to trusted configuration.

Use `auth_default_redirect_url(next_page,routes,secure)?` to resolve an explicitly configured destination with the same target validation. Absent configuration returns `AuthViewError.MissingNextPage`.

For login, the fallback is the optional `login_default` request callback, then `login_next`, then `login_redirect`. Logout uses `logout_next`, then `logout_redirect`. AuthLocation supports local paths, named routes, lazy reverse URLs and explicitly trusted external destinations. Never derive the trusted configuration from the request. When `redirect_authenticated` is enabled, directing an authenticated visitor back to the same login path raises `AuthViewError.RedirectLoop`.

Run `blood test --frozen --engine native auth_views_tests.blood` from the framework directory.
