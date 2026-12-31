# HTTP view decorators

Wrap a view with an ordered list of `ViewDecorator` values. The first entry runs first on the request. The last entry runs first on the response. A method rejection, failed precondition or cache hit skips the underlying handler and the remaining inner decorators. Outer response decorators still run.

## A public read-only view

```blood
priv fn about(_req: WebRequest) -> http.Response {
    http.Response.ok("About this service")
}

let runtime = ViewRuntime {}
let page_view = DecoratedView.new(about,[
    ViewDecorator.require_safe(),
    .ConditionalPage,
    .VaryOnHeaders(["Accept-Language"]),
    .CacheControl([("max_age","60"),("public","")]),
])
let result = page_view.dispatch_sync(req,mut runtime)?
```

Inside a request handler, return `result.response`. The remaining fields on `ViewResult` report task dispatch, handler invocation, cache hits, frame exemptions, CSRF processing and security warnings. The direct path needs `std.sys.Random`, `std.sys.Clock` and `PasswordEngine`. `page_view.wrap([.NeverCache])` creates an independent view with the new entry outside its existing chain.

### Scheduled handlers

Use `DecoratedView.task(name, entries)` and supply a shareable `TaskViews` service. The name is a server-side configuration value. A worker resolves it inside a structured child task. This keeps mutable request services and raw callback pointers out of worker threads.

```blood
priv layer Pages: TaskViews {
    fn invoke(name: str, req: WebRequest) -> http.Response {
        if name == "about" { return about(req) }
        http.Response.status(404)
    }
}

provide { std.sys.Host, PasswordEngine, Pages, std.tasks.Tasks = std.tasks.PoolTasks } {
    let runtime = ViewRuntime {}
    let view = DecoratedView.task("about",[.VaryOnCookie])
    let result = view.dispatch(req,mut runtime)
    assert result.task_started
}
```

`dispatch` handles both callable kinds. `is_async()` inspects the actual handler variant after wrapping. The task joins before response middleware runs. A short circuit starts no child. Calling `dispatch_sync` on a task view fails with `ViewDispatchError.SchedulerRequired`. The API uses Blood structured concurrency. It does not expose a Python event loop, ASGI interface or Python reflection.

### Existing handlers with services

Use the split API to retain access to a specific database handle or other caller-owned state.

```blood
let chain = DecoratorChain { entries: [ViewDecorator.require_get(), .NeverCache] }
let call = chain.begin(req,mut runtime)
let reply: Option<http.Response> = if call.needs_view() {
    .Some(Site.respond(call.request))
} else { .None }
let output = call.finish(mut runtime,move reply)
```

Always pass `call.request` to the inner view and complete the call once with `finish`. Supplying no response when one is required produces HTTP 500.

For route-specific middleware, implement `DecoratorRules.for_route(name)` returning a `DecoratorChain` and provide `DecoratedSite(settings)` over an existing `Site`. This layer creates a request-local runtime. For page caching across requests retain a `ViewRuntime` in your own adapter. The live gateway still checks host, method, request limits and CSRF before site dispatch. An example in `framework/view_decorator_chain_tests.blood` exercises the gateway with `TestClient`.

## Available wrappers

| Wrapper | Behavior |
| --- | --- |
| `.RequireMethods([.Get,.Put])` | Enforces the exact method list and returns HTTP 405 with `Allow` otherwise. GET does not imply HEAD here. |
| `ViewDecorator.require_safe()`, `require_get()`, `require_post()` | GET and HEAD, GET alone, or POST alone. |
| `.Condition(ViewCondition { ... })` | Calls optional validator functions before invoking the view. A match can short-circuit with 304 or 412. |
| `.ConditionalPage` | Applies the framework's conditional GET filter after rendering. Its generated ETag uses the framework's body digest. |
| `.VaryOnHeaders([...])`, `.VaryOnCookie` | Merges header names case-insensitively and respects a wildcard. |
| `.CacheControl([...])` | Converts underscores to hyphens. An empty value is a flag. Keep contradictory public/private directives out of production configuration. |
| `.NeverCache` | Sets private revalidation and no-store directives. Preserves an existing Expires value. |
| `ViewDecorator.cache_page(seconds, prefix)` | Uses the runtime's page cache for public representations. Use `.CachePage(PagePolicy { ... })` for detailed configuration. |
| `.GzipPage` | Negotiates gzip for eligible public responses. Preserves identity for short, already encoded, range or private content. |
| `.XFrameOptionsDeny`, `.XFrameOptionsSameOrigin`, `.XFrameOptionsExempt` | Set a response header or signal an exemption to `FrameOptionsMiddleware`. |
| `.NoAppendSlash` | Exposes slash policy to `DecoratorChain.register(mut common, route_name)`. |
| `.CsrfProtect` | Checks unsafe methods and returns 403 plus a structured warning on rejection. |
| `.RequiresCsrfToken`, `.EnsureCsrfCookie` | Prepare a masked token without rejecting the request. The native request is eager and both prepare a cookie. |
| `.CsrfExempt` | Marks the wrapped view exempt from the optional runtime CSRF middleware. It cannot undo gateway checks. |

For a `ViewCondition`, the ETag callback returns `Option<str>`. The last-modified callback returns `Option<FormMoment>`, with a missing offset interpreted as UTC. Supply a quoted tag or a token that can be quoted. Use preconditions before writes. A response-only filter cannot undo a write.

## Deployment boundaries

- Use the normal gateway, or enforce trusted host and transport validation and CSRF in your adapter before dispatch. Direct calls default to only the declared decorators. Set `runtime.enforce_csrf = true` to also enable the outer runtime check. Forward `result.warnings` to the application's security logger. Runtime cookie options are in `runtime.csrf_cookie`.
- Place access checks outside page caching. Only cache public representations. Set `Vary` inside the cache wrapper so the cache can observe the relevant headers when storing the result. The runtime disables page caching across the chain for token wrappers, never-cache and explicit private, no-cache or no-store policies. It also disables compression for token wrappers, never-cache, private, no-store and no-transform policies. For a public renderer returning plain text use `cache_page(seconds, render, prefix)` followed by `dispatch(req, mut cache)` on the returned object.
- The gateway's default frame and slash policies are independent. If the application owns those policies through `FrameOptionsMiddleware` or `CommonMiddleware`, configure the corresponding outer gateway settings consistently. Frame exemption is carried as trusted response metadata and is never read from a client header. A `FrameOptionsMiddleware.choose` callback can use route and response context when no explicit frame header is present.
- Do not compress secret-bearing bodies or data that combines user input with secrets. Generate tokens only on private pages.

## Streaming responses

`GzipStream.new(req, move stream)?` wraps an unconsumed `StreamingHttpResponse`. `GzipStream.file(req, move file_response)?` takes ownership of a `FileResponse`. Call `next()` for successive byte blocks and `close()` if the consumer stops early. For a bounded buffer, `getvalue(limit, max_chunks)?` defaults to 8 MiB and 65,536 chunks. Pass zero for the constructor's optional random padding limit only for deterministic tests.

The stream produces one gzip member per input block and pads the first header. Use a decoder that handles concatenated members. This can compress less efficiently than a single buffered member. Unknown stream lengths are left to the transport. `TaskGzipStream.new(req, name)?` uses `StreamChunks.read(name,index)` and the task scheduler to request and encode one chunk at a time. Both variants expose `status_code()`, `items()` and `next()` for a streaming transport. The built-in `Site` uses a buffered response. Call `to_http(limit, max_chunks)?` on an untouched stream for that transport. This method refuses partial responses and defaults to the same 8 MiB and 65,536 chunk bounds.

```blood
let source = StreamingHttpResponse.new(["first page", "second page"], "text/plain")?
let stream = GzipStream.new(req, move source)?
let response = stream.to_http()?
```

`req.conditions().filter_stream(req.method, stream)?` can return a replacement 304 or 412 when validators already exist. It never consumes the source to generate an ETag. Close a replaced stream after accepting the replacement.

## Verification

Run the following inside `framework`.

```sh
blood test --frozen --engine native view_decorators_tests.blood view_decorator_chain_tests.blood view_text_page_tests.blood view_stream_middleware_tests.blood
```

The 78 named ports comprise 71 HTTP decorator methods and seven middleware methods from Django 5.2.20's `tests/decorators` and `tests/middleware/tests.py`. Async ports verify scheduled dispatch with a real task service. The HTTP decorators do not implement Python's descriptor binding, class method argument errors, request proxy introspection or wrapper metadata copying. Transport framing remains the HTTP server's responsibility.
