# Cross-site request forgery protection

The [gateway](../framework/web.blood) checks the host and parses the form before an application view runs. GET, HEAD, OPTIONS and TRACE are treated as safe. For every other method, it checks the request source and verifies a submitted token against the CSRF cookie. A failed check returns a generic HTML 403. The default does not reflect the offending URL or cookie in the response.

## HTML forms

Set `csrf_token` in the view context from `req.csrf_token`. Put `{% csrf_token %}` inside the form. Return the HTML through `briar.add_csrf_cookie(response,req.csrf_secret,req.secure)`. POST uses a nonempty `csrfmiddlewaretoken` field first. Otherwise, the client can send the token in the configured header, normally `X-CSRFToken`. PUT and DELETE always use the header.

For custom GET and HEAD error pages, set `Settings.missing_page` to an optional template source. The error context contains `request_path` and `csrf_token`. A successful render sets the CSRF cookie and varies on Cookie. Additional requests get a new mask over the original secret. The status defaults to 404 and must be in the range 400 to 599. The default missing page without a template does not generate a token.

## Storage and request adapters

Use a fresh `CsrfGuard` per request if an adapter controls both request processing and response finalization. A guard verifies against the incoming value even after a later rotation. The following uses an existing `Session` and an already validated request authority. Only the server should supply the transport settings.

```blood
let guard = briar.CsrfGuard.from_session(mut session)?
guard.process_view(submission,settings)?
let ctx = briar.Context.new()
guard.context(mut ctx)?
let html = briar.render_template("<form method=\"post\">{% csrf_token %}</form>",ctx)?
guard.finish_session(mut session)?
```

Use `guard.render(source,ctx)?` instead of explicitly populating the context when token access should be lazy. The inline renderer requests a token only when a tag or variable is evaluated. It restarts the isolated render with a masked value on demand, committing the guard state on success. A page that skips the token branch can stay cacheable.

Persist the updated session through the session middleware. An unchanged secret does not mark the session as modified. For cookies use `CsrfGuard.from_cookie` and `finish_cookie` with `CsrfCookieOptions` for name, lifetime, scope, SameSite, Secure and HttpOnly. A guard accepts masked and bare incoming secrets. Finalization writes the bare secret once when a token has been requested, rotated or repaired. Repeating finalization without a change leaves the response alone.

`CsrfRequestStore` owns optional session state and supports a configurable choice of storage. Missing session middleware produces a configuration error. The built-in gateway still uses its CSRF cookie, so selecting a session store inside a view cannot replace the earlier gateway check.

`process_view` defaults to `.Protect`. `.ProtectAndEnsureCookie` also requests a token. The standalone `.EnsureCookie`, `.TokenOnly` and `.Exempt` modes do not verify unsafe submissions. They apply only to adapters that explicitly select them. Keep protection on for state-changing endpoints.

## Source and error handling

`CsrfSubmission` carries a method, host, optional Origin and Referer, POST value and header value. Origin takes precedence. Without it, HTTPS requests require an HTTPS Referer. Exact and wildcard Origin checks include the scheme. HTTPS Referer checks compare the authority against trusted hosts including any port. Keep the externally visible port explicit when a proxy rewrites it. Never take that configuration directly from user-supplied headers.

`verify` returns a typed rejection. `check` can instead append a request-local warning and produce an optional response. A caller controls log retention. Warnings can include submitted URLs. The default error response omits those details. Debug output HTML-escapes them. For custom POST readers, a disconnected upload may fall back to a header, while other I/O failures propagate.

See the [source checks](../framework/csrf_middleware_tests.blood), [cookie and session tests](../framework/csrf_guard_tests.blood) and [adapter tests](../framework/csrf_adapter_tests.blood). The [operations guide](operations.md) tracks remaining release requirements.
