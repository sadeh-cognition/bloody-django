# Protecting views with auth decorators

`AuthEndpoint` wraps a Blood function, a stateful service handler or a task handler. It resolves the user from a trusted provider on every dispatch. An endpoint without guards accepts anonymous requests unless login middleware also protects its route.

## A file-backed application

Call the endpoint after routing and CSRF validation. This example uses `start_session()` and the standard auth tables. The path comes from application configuration.

```blood
priv fn show_report(_request: WebRequest, _user: User) -> http.Response {
    http.Response.ok("Report")
}

priv fn report(file: str, req: WebRequest) -> http.Response
    needs { std.sys.Fs, std.sys.Random, std.sys.Clock, std.tasks.Tasks }
    fails { bsqlite.Error, AccessError } {
    let endpoint = AuthEndpoint.view(show_report)
        .permission_required("reports.view_report",true)
        .login_required(AuthRedirect { login_url: "/login/" })
    provide { SessionEndpointUsers(file.clone()), FunctionEndpoints } {
        endpoint.dispatch(req)?
    }
}
```

The last wrapper runs first. This example redirects anonymous visitors to the login page with a local `next` parameter. A signed-in visitor missing the grant receives `AccessError.Denied`, which the application's error handler should map to 403. No denied request invokes the report handler. Keep database and configuration failures distinct from permission denials.

- `login_required()` requires an active authenticated user. `AuthRedirect` supports a custom login URL, parameter name and return origin using the existing access policy's URL checks.
- `permission_required(name)` and `permissions_required(names)` require every named grant. Pass `true` for the second argument to raise a denial instead of redirecting. Empty permission lists and invalid names fail with `AccessError.InvalidConfiguration` on dispatch. Django accepts empty lists as vacuously satisfied.
- `login_not_required()` sets the public-route marker. Pass `endpoint.login_rule("route_name")` into `LoginRequiredMiddleware.rules` to apply that marker. Explicit guards on the endpoint still run. Configure the login page itself as public.
- `user_passes_test("name")` invokes the application's registered predicate, including for anonymous requests. Supply `true` as the second argument for a scheduled predicate on an ordinary view.

## Session providers and tasks

`SessionEndpointUsers(file)` handles ordinary sessions. It rejects a key with an existing backend binding. For sessions created with `AuthBackends.start()` on a single database backend, use `BoundEndpointUsers(file,"app.Database")` with that backend's exact name. Both providers use a fresh SQLite connection per lookup. For custom authentication or permission backends, implement both methods of `EndpointUsers` with the application's configured chain. Never take a username, permissions, backend identifier or database path from the incoming request.

`FunctionEndpoints` supports direct functions with built-in guards. Supply an `EndpointHandlers` layer when using named callables, task handlers or custom predicates. Its `invoke` method receives the configured handler name, request and current user. Its `satisfies` method receives the predicate name and user. Return an error for an unknown predicate.

`AuthEndpoint.callable("name")` runs the service handler directly. `AuthEndpoint.task("name")` runs the identity lookup, each check and the permitted handler in sequential scoped child tasks. `is_async()` describes the handler and survives decoration. Install a Blood task provider at the application boundary. These are joined Blood tasks, with no Python coroutine runtime. No SQLite handle crosses a task boundary.

Checks on separate connections do not form a transaction with the handler. Recheck sensitive writes inside the write transaction. See `framework/auth_decorators_tests.blood` for working service implementations, task providers and tests of grant revocation and backend binding.
