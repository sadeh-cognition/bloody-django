# Requiring login across a site

`LoginRequiredMiddleware` is an opt-in guard for an application's `Site.respond`. Run it after the gateway resolves a route and applies its method and CSRF checks. Unlisted routes require login. Each exemption applies to an entire route name, so assign unique names and keep the exemption list small. Make the login form public.

```blood
let guard = LoginRequiredMiddleware { rules: [
    LoginRule.public_route("accounts:login"),
    LoginRule.public_route("admin:login"),
    LoginRule.public_route("home"),
    LoginRule { route_name: "admin:index", login_url: .Some("admin:login") },
] }
let decision = guard.process(mut db,req,routes) ?? return http.Response.status(500)
let identity = match decision {
    .Redirect(reply) => return reply.clone(),
    .Continue(current) => current.clone(),
}
// Pass identity.user to the view's own checks.
```

The example requires `std.sys.Fs` and `std.sys.Clock`. The configuration is shareable across site workers. `routes` is the application's route list, used to reverse named login URLs without parameters. The guard accepts a local path or an explicit HTTPS login URL. A remote destination requires the trusted `return_origin` described in [access policies](auth-access.md). Never derive it from request headers.

`LoginRule.login_url` and `LoginRule.redirect_field_name` override site defaults. The default login path is `/accounts/login/` and the default return parameter is `next`. Supply `.Some("")` for the parameter on sensitive pages where forwarding the destination would expose information. The actual login view must validate a requested destination before using it. The bundled account login view retains its fixed redirect.

The guard resolves `sessionid` against active accounts. `request_identity(mut db,req)?` exposes the same lookup without enforcing login. It returns an anonymous user and no session key for an absent, invalid, expired or revoked session. It does not erase the browser cookie. The optional last argument of either method accepts an `AuthBackends` chain for sites that issue sessions through `chain.start`. Pass the same configured chain on every request to enforce the backend binding. Treat session keys as sensitive.

A public route can receive anonymous visitors and signed-in users. Protected routes still need permission, staff and object checks. Apply [AccessPolicy](auth-access.md) or the view's existing checks to the resolved user. Duplicated exemptions for one route, missing configuration, unresolved route names and a login destination that redirects to itself are errors. Never continue to the view after a processing failure.

The test site exercises real cookie and CSRF handling through `TestClient`, including public and protected routes, login overrides, administrator redirects, login key rotation and session invalidation. It leaves the Polls routes unchanged. From `framework/`, run `blood test --frozen --engine native auth_middleware_tests.blood`.

## Checking imported middleware settings

Use `AuthMiddlewareStack` when translating the middleware list of a Django installation. Supply the configured paths and any custom middleware ancestry from trusted application settings.

```blood
let stack = AuthMiddlewareStack {
    paths: [
        "django.contrib.sessions.middleware.SessionMiddleware",
        "accounts.ProjectAuthentication",
        "django.contrib.auth.middleware.LoginRequiredMiddleware",
    ],
    subclasses: [("accounts.ProjectAuthentication","django.contrib.auth.middleware.AuthenticationMiddleware")],
}
let issues = stack.check()
let identity = stack.identity(mut db,req)?
```

The check reports `auth.E013` when the first login-required middleware has no preceding authentication middleware. It recognizes the three built-in class names, their full paths, and explicitly registered subclasses. It ignores unknown classes, ambiguous parents and inheritance cycles. The stack imports no Python modules and executes no third-party middleware.

The identity lookup requires a session middleware before authentication and checks the configured order. It reads a server-side session and can return an anonymous identity. A browser without a session cookie is a normal anonymous request. A missing session middleware is a configuration error. Apply the route's access rules separately.

Remote login redirects from this guard require a valid HTTPS destination. Django tests using a plaintext remote destination or a malformed URL with no authority remain outside this behavior.
