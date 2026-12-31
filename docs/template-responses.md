# Deferred template responses

A view can select a template, set response headers and hand off rendering to middleware. The `TemplateResponse` type uses the same `Templates` engine as [ordinary templates](templates.md) and renders to a buffered `HttpResponse`. Its request and context are owned snapshots.

## Return a page

This example uses the `briar` namespace. Pass a `WebRequest` from the view. Handle or propagate the declared failures at the HTTP boundary.

```blood
pub fn index_page(request: WebRequest) -> http.Response
        fails { TemplateResponseError, TemplateError, ContextError, ResponseError, ResponseCookieError } {
    let templates = Templates.new()
    templates.add("index.html","<h1>{{ title }}</h1><p>{{ request.path }}</p>")
    let engines = TemplateEngines.new()
    engines.register("django",move templates)

    let context = Context.new()
    context.set("title","Recent polls")
    let page = TemplateResponse.new(request,.Named("index.html"),context)?
    page.processors = [ContextProcessor.request()]
    page.set_header("X-Example","polls")?
    page.to_http(engines)?
}
```

`TemplateResponse.simple` omits the request. Both constructors accept a named template, `.Candidates(["article.html","fallback.html"])`, or `.Source("...")` for an application-supplied template. Keep untrusted values in the context. Candidates are tried in list order, then by engine registration order. Set `page.using` to select a specific engine. Syntax errors in a matching template stop resolution.

Use `page.routes` to resolve URL tags against the current request's route collection. `Context.set_reference_time` supplies the clock for the template's `now` tag. The `U` marker renders Unix seconds. The `u` marker renders six fractional digits. Local display offsets do not change the Unix instant.

## Control the render lifecycle

- `rendered_content(engines)?` previews the current context without changing the response.
- `render(engines)?` finalizes the body once. It returns an `HttpResponse`. Use `to_http(engines)?` when sending the transport response, including cookies. Set any cookies on `page.cookies` first.
- `content()?` and `iter()?` reject access before a successful render or an explicit `set_content` or `set_bytes` call. A failed render can be retried after correcting the template or context.
- `add_post_render_callback` accepts `fn(mut HttpResponse) -> Option<HttpResponse>`. Callbacks run in order. Return `.None` to keep the current response, or `.Some(reply)` to pass a replacement to the next callback. Use the first render's return value when callbacks may replace the reply. A later render returns the original finalized response. Late callbacks run immediately.
- `patch_vary_headers` updates the Vary header without rendering. `contains_text` checks the expected status and body, rendering a deferred response on demand.

## Stack context values

`ContextStack` keeps a built-in frame and optional layers of typed values. `push` and `update` mutate the stack. `pop` restores its previous frame. For a scope that ends on every return path, create a child snapshot with `pushed` or `updated`. `set_upward` updates the closest existing key, and `setdefault` assigns only a missing key.

```blood
let context = ContextStack.new([("title",.Text("Articles"))])
let child = context.pushed([("title",.Text("R&D")),("page",.Integer(2))])
let body = child.render_source(Templates.new(),"{{ title }} / {{ page }}")?
assert body == "R&amp;D / 2"
assert context.require("title")? == .Text("Articles")
```

`render_context` limits lookups to the top frame. `for_request` keeps separate frames for the supplied defaults, context processor results and later assignments. A `ContextProcessor` receives a `WebRequest` and returns `.Some` of a list of name and value pairs. Returning `.None` fails binding with the processor's name. Processor data is computed on binding and does not persist in the caller's stack. Explicit response context values take precedence. The built-in request processor exposes the path, language and secure flag. A nonempty request CSRF token is added separately.

`.Text` values autoescape. Reserve `.Safe` for already escaped markup. `.Reference` compares an opaque identity and a display caption without exposing application methods. `.Mapping` and `.List` support nested values. The binding depth limit is 48.

## Snapshots and public caching

`snapshot()?` serializes a finalized response into versioned JSON. `BakedResponse.restore(saved)?` validates the transport data before returning a response that has no template state. Request objects, processors and callbacks are excluded. The format is specific to Blood and intended for trusted storage. Treat the response body and output cookies as potentially sensitive.

`TemplatePageCache.new(capacity)` is an optional process-local cache for explicitly public GET pages. Call `cache.render(mut page,engines,page_key,now,lifetime)?` with monotonic seconds and a distinct page key for each view, configuration and content variant. Use the returned HTTP reply directly. Cache hits leave the pending response untouched. Avoid caching personalized content. The cache bypasses requests with credentials, cookies, CSRF tokens, ranges or cache directives, and replies with Vary, cache-control headers, Set-Cookie or callbacks. It separates paths, queries, host, scheme, origin, language and engine aliases. This is a bounded public page cache, with no distributed backing.

## Verification

Run the following inside `framework`.

```sh
blood test --frozen --engine native template*tests.blood
blood test --frozen --engine native --asan template_stack*.blood template_response*.blood
```

The batch includes 51 direct Django 5.2.20 methods and seven related checks. The related checks use Blood's JSON snapshot and independent native engine registrations. They do not execute Python pickle or Jinja2. The cache fixture advances an explicit test clock instead of sleeping. Context tests use isolated child scopes for Python's context-manager operations.
