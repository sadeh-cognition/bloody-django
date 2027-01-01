# Middleware for Briar applications

## Canonical URLs

Wrap the site's route table with `CommonSite` to redirect missing trailing slashes only where a matching route exists. Use the same host allowlist here and in the gateway. Turn off the gateway's simpler slash handling when this layer owns redirects.

```blood
provide { std.sys.Host, PasswordEngine, BooksSite } {
    let policy = CommonSitePolicy {
        allowed_hosts: ["localhost"],
        no_append_slash: ["webhook"],
        redirect: RedirectOptions { permanent: true, preserve_request: true },
    }
    provide { CommonSite(move policy) } {
        let client = TestClient.new(Settings { append_slash: false })?
        let reply = client.get("/books/12?edition=2")?
        assert reply.status == 308
        assert reply.header("Location") == .Some("/books/12/?edition=2")
    }
}
```

This assumes `BooksSite` registers a GET route for `/books/<int:pk>/`. Existing explicit routes have priority. The layer adds slashless aliases for literal and converter routes and can return a redirect or an error for those aliases. It only sees requests passed by the gateway. Allowed methods, host checks and CSRF still apply. The test in `framework/middleware_common_tests.blood` exercises these interactions.

For direct use, construct `CommonMiddleware` with `routes` or call `policy.with_routes(move routes)`. Call `process_request(req)?` before the view. If it returns no response, call `process_response(req,move response)?` after the view. Only 404 responses qualify for a slash redirect. `dispatch(req,handler)?` combines both steps for a plain function returning `HttpResponse`. Each call accepts a final optional route override such as `.Some(alternate)`. The standalone functions also support regular expression routes. `process_stream(req,stream)?` returns an optional replacement redirect without reading the stream. HTTP framing and content length stay with the transport.

* `append_slash` defaults to true. `no_append_slash` lists route names to exempt.
* `prepend_www` requires both the original and the prefixed hostname to be allowed. The scheme, port and query are preserved. `disallowed_user_agents` accepts regular expressions. Invalid patterns produce a configuration failure.
* The default redirect is 301. Set `preserve_request` to retain method and body with 308 or 307. Set `permanent` to false for a temporary redirect. In debug mode an attempted slash redirect of POST, PUT, PATCH or DELETE returns `CommonError.UnsafeRedirect`. The site layer translates this to 400.

## Request hooks and deferred rendering

`MiddlewareChain.load(hooks,debug)?` initializes synchronous hooks from the inside out. A factory returns `.Use` to enable a hook or `.Skip(reason)` to omit it. In debug mode the latter records structured entries in `chain.diagnostics` for a logging adapter. Missing factories returning `.Missing` and unsupported capabilities fail configuration. Use the task dispatcher below when the application mixes inline and scheduled middleware.

```blood
priv fn record_status(mut state: MiddlewareState, mut response: HttpResponse) -> Option<MiddlewareFault> {
    state.notes.push("status ${response.status_code()}")
    .None
}

priv fn hello(req: WebRequest) -> MiddlewareReply {
    let page = TemplateResponse.new(req,.Source("Hello")) ?? return .Error(.Internal)
    .Deferred(move page)
}

priv fn serve_hello(req: WebRequest) -> http.Response {
    let hook = MiddlewareHook { name: "Status", process_response: .Some(record_status) }
    let chain = MiddlewareChain.load([hook]) ?? return http.Response.status(500)
    let result = chain.dispatch(req,hello) ?? return http.Response.status(500)
    MiddlewareResult.to_http(move result) ?? http.Response.status(500)
}
```

Each dispatch has its own `MiddlewareState` with `request`, `values` and `notes`. Request and view hooks run in order. Either can supply an early reply. A request hook that intercepts the call leaves only previously entered hooks to unwind. Template hooks run in reverse before rendering. Response hooks run in reverse and see the rendered response. `MiddlewareResult.to_http` applies deferred response cookies. Pass `TemplateEngines` as the final argument to dispatch or finish for named templates.

Use `let call = chain.begin(req)` around an effectful view. Invoke the view with `call.state.request` only when `call.needs_view()`. Finish with `MiddlewareCall.finish(move call,move outcome,engines)?`. The outcome may be `.Missing` when intercepted. An executed view must return `.Ready`, `.Deferred` or `.Error`. Keep callback-bearing chains local to a worker because a shareable `Site` cannot capture them.

A view fault or a rendering failure runs exception hooks inside out. An unhandled fault becomes 400 for bad or suspicious requests, 403 for denied access, 404 for missing content, or 500 for an internal or rendering error. An optional `chain.error_handler` can build a custom or deferred response. A failed error template falls back to an empty 500. Translate service failures to these public faults in the view and keep private diagnostics out of responses.

## Task middleware

Implement `MiddlewareWorkers` as a shareable Blood service and provide `std.tasks.Tasks`. Call `TaskMiddleware.load(entries, MiddlewareOptions { async_client: true, debug: true })?` during setup. Each `MiddlewareMode` declares its name and sync and async capabilities. Factories run from the innermost layer out. The registry calls `setup` once per entry. Returning `.Skip` preserves the inner mode. In debug mode the chain records handler adaptations and skipped entries.

Use `dispatch(request)?` on an already resolved request or `route(request,.Some(patterns))?` to resolve a route. The service receives the selected name, phase, dispatch mode and request-local exchange. Return the updated exchange. Middleware can intercept in the request or view phase, transform a deferred page before rendering, handle a view or render error, or replace a response. The handler phase receives the resolved view name. The result includes the response, request notes and structured diagnostics. Keep diagnostics private.

The task boundary transfers owned data. Scheduled phases run on scoped Blood tasks that are joined in middleware order. A `TaskPage` carries scalar context fields, rows and an inline or named template. Set `scheduled` to render on a worker. The service creates the template engines where rendering takes place. This API has no external event loop and does not transfer arbitrary closure values between workers. See the [complete service and tests](../framework/middleware_tasks_tests.blood).

## Broken link notifications

Configure `BrokenLinkEmailsMiddleware` with `mail: MailSettings { managers: [("Web team","web`example.com")] }` and `allowed_hosts`. Call `notice(req,status)?` for an optional `EmailMessage`, or `process_response(req,move response,mut outbox)?` for best-effort recording in `MailOutbox` with the original response returned. No SMTP delivery occurs.

Only referred 404s outside debug mode qualify. The filters skip self references, missing or malformed referrers, external searches, and configured `ignore_urls` or `ignore_agents` regular expressions. `ignore_request` can supply an additional predicate. Reports omit query strings and IP addresses. Paths can contain private information, so filter sensitive routes before delivery and apply rate limits in the delivery service.

## Tests

From `framework/` run the targeted tests with the package lock in place.

```sh
blood test --frozen --engine native middleware_common_tests.blood middleware_broken_links_tests.blood middleware_chain_tests.blood
```

