# Testing through the application

[Briar's in-process client](../framework/client.blood) sends requests to a `briar.Site` through the same `briar.Gateway` used by the server. It uses Blood's `http.call_req` to exercise HTTP/1.1 framing, middleware, routing and response headers without listening on a port. Each client owns a cookie jar. A separate client represents a different visitor.

## Save a note in a generated project

The following example works in the Notebook workspace generated with `polls startproject`. Find it in `app/main_tests.blood` and run `blood test --frozen app/main_tests.blood` in that workspace. A temporary database lets the test exercise the real migrations, view and form without touching development data. The helper closes its connection before the first request opens another one.

```blood
namespace site

priv fn prepare_notes(path: str)
    needs { std.sys.Fs, std.sys.Random, std.sys.Clock } fails { bsqlite.Error } {
    let db = briar.open_database(path)?
    defer bsqlite.Database.close(move db)
    briar.db_migrate(mut db, history(), 2)?
}

test "saving a note requires the form token and follows the redirect" {
    provide { std.sys.Host, briar.PasswordEngine } {
        let dir = std.r#test.TempDir.with_prefix("notebook")?
        defer std.r#test.TempDir.close_quiet(move dir)
        let path = dir.join("notes.db")?
        prepare_notes(path)?

        provide { Notebook(move path) } {
            let client = briar.TestClient.new()?
            let form = client.get("/")?
            assert form.status == 200
            assert client.cookie("csrftoken").is_some()
            let fields = [("text", "Tea & coffee")]
            assert client.post("/", fields)?.status == 403
            let saved = client.submit("/", form, fields, true)?
            assert saved.status == 200
            assert client.redirects.len() == 1
            assert client.redirects[0] == ("/", 302)
            assert saved.body_text()?.contains("Tea &amp; coffee")
        }
    }
}
```

The first POST intentionally leaves out the CSRF field. `submit` then extracts the hidden value rendered by `{% csrf_token %}` in the GET response, encodes the supplied fields and appends the token. The matching cookie is sent automatically. This exercises the CSRF check on both requests.

## Client API

Bind the site in a `provide` block, then call `briar.TestClient.new()?`. The defaults use HTTP and `localhost`. For a secure request on a custom host, pass `briar.TestClient.new(briar.Settings { scheme: "https", allowed_hosts: ["app.test"] }, "app.test")?`. This simulates the origin and Secure cookie rules inside the application. It does not negotiate TLS.

| Operation | Usage |
| --- | --- |
| Read | `client.get(path, follow, headers)?` |
| POST form fields | `client.post(path, fields, follow, headers)?` |
| Submit a form with a CSRF token | `client.submit(path, form_response, fields, follow, headers)?` |
| Send any method with raw bytes | `client.request(method, path, body, headers, follow)?` |
| Extract a template token | `briar.TestClient.csrf(form_response)` returns an optional string. |
| Look up a stored cookie | `client.cookie(name, path)` defaults to the root path. |
| Reset the cookie jar | `client.clear_cookies()` |

Pass fields and headers as sequences of string pairs. This preserves duplicate form keys. All headers default to empty. The client owns the `Host` and `Cookie` headers and supplies a same-origin `Origin` for unsafe methods unless explicitly overridden. Form methods set `Content-Type` themselves. For JSON or multipart bodies use `request` with the appropriate content type and an `X-CSRFToken` header.

Responses use `http.TestRes`. Check `reply.status`, `reply.header("Location")`, `reply.headers_all("Set-Cookie")`, `reply.body`, `reply.body_text()?` or `reply.json<MyType>()?`. The `error` field records transport or parser failures. HTTP errors such as 403 and 404 are normal responses.

## Requests with metadata and assertions

Use `TestClient.send` when a test needs the submitted request, redirect chain, or Django-style response assertions. This API uses the same gateway, host checks, transport and cookie jar as `get` and `post`. Existing methods continue to return `http.TestRes` directly.

```blood
let options = briar.ClientOptions.form([("text", "Tea & coffee")])
options.follow = true
options.auto_csrf = true
let saved = client.send(.Post, "/", options)?
client.assert_redirects(saved, "/")?
saved.assert_contains("Tea &amp; coffee")?
assert saved.request.meta.get("REQUEST_METHOD") == .Some("GET")
assert saved.raw.status == 200
```

`auto_csrf` defaults to false. Enabling it in a test creates a matching cookie and masked token for unsafe methods when needed. The gateway still checks the cookie, the token and the origin. Explicit headers and submitted form tokens take precedence. Keep using `submit` when testing an actual form’s CSRF field.

```blood
let filter = briar.ClientOptions {
    query: [("tag", "blue"), ("tag", "red")],
    headers: [("Accept", "application/json")],
}
let listing = client.send(.Get, "/api/items/", filter)?
assert listing.request.web.query.getlist("tag") == ["blue", "red"]
let payload = listing.json()?
briar.assert_json_equal(std.json.encode(payload), "{\"items\":[]}")?
```

The following options work with `send` and the standalone request factory.

| Input | Behavior |
| --- | --- |
| `ClientOptions.form(pairs)` or `data` | GET and HEAD replace the URL query. Other methods send URL-encoded fields. `data` supports typed `UrlParameter` values, including repeated lists. |
| `query` | Replaces the URL query independently of a non-GET body. GET and HEAD reject simultaneous `data` and `query`. |
| `text` and `content_type` | Encode a string using UTF-8 by default or UTF-16, Latin-1, Latin-9 or KOI8-R when requested. |
| `body` | Use raw bytes as supplied. Send only one body representation. |
| `ClientOptions.json(value)` | Serialize a `std.Json` value with the JSON content type. |
| `headers` or `environ` | Supply headers by HTTP name or WSGI-style key. Request headers override factory defaults. Host, Cookie and message framing are reserved. |
| `secure` | Use `.Some(true)` or `.Some(false)` to override the scheme on a single request. |

`send_lazy(method, LazyUrl, options)` reverses a named link against the active site before dispatch. `client.set_cookie("theme=dark; Path=/")?` validates and stores a single Set-Cookie field, including its scope and expiry.

`ClientResponse.raw` retains the transport result. `request.web` and `request.meta` describe the final submitted request before middleware and application state changes. They are reconstructed from the outgoing data and URL patterns. In particular, they do not capture view-local session state, template context or middleware-generated CSRF secrets.

- `assert_contains(text, count, status, prefix)` checks status 200 and at least one match by default. Supply `.Some(0)` for zero, or use `assert_not_contains`. `assert_bytes` examines binary data directly. `assert_message` resolves a lazy translated message.
- `header(name)` is case insensitive. `text()` decodes the response charset. `json()` requires `application/json` or an application media type ending in `+json`. `assert_json_equal` and `assert_json_not_equal` parse both arguments and compare objects independently of key order.
- `assert_url_equal` compares the URL and its decoded query pairs. It follows Django 5.2’s implementation, which sorts pairs, ignores blank query values and keeps duplicate counts.
- `client.assert_redirects(response, expected, RedirectExpectation { status: 301, target_status: 200 })` checks the redirect’s original status, final destination and target status. Defaults are 302 and 200. For an unfollowed response it sends one GET request unless `fetch: false` is set. This request runs the view and can update cookies.

### Redirects in send

Set `follow: true` to collect `response.redirects`. In this interface 301, 302 and 303 switch to GET. A 307 or 308 preserves the method and entity. When a GET or HEAD was sent with explicit parameters, they take precedence over the next location’s query on 307 and 308. A repeated location and status produces `ClientIssue.RedirectCycle(last)`. Exceeding `client.max_redirects` produces `ClientIssue.RedirectLimit(last)`. Both carry the last response.

Cross-origin visits require both a permitted hostname in `Settings.allowed_hosts` and an exact destination origin in `ClientOptions.redirect_origins`, including scheme and nondefault port. These are still in-process visits to the supplied site. No external server is contacted. The client drops custom and authorization headers when crossing origins and selects cookies for the destination. An allowed 307 or 308 can still forward the body, so only allow trusted test origins.

### Testing a view without middleware

```blood
let factory = briar.RequestFactory.new([("X-Example", "default")])
factory.load_cookies("theme=dark; Path=/")?
let req = factory.get("/items/?page=2")?
assert req.web.query.get("page") == .Some("2")
assert req.meta.get("SERVER_NAME") == .Some("testserver")
```

Pass `req.web` to a view directly. `factory.request(method, path, options)` accepts all eight client methods. The factory builds a request without dispatching a route or running middleware. Its cookie inputs are header pairs, without the expiry or scope handling of a browser jar. `TestPayload.new(req.web.body)` supplies a forward-only stream with bounded `read` and `readline`. Writes after reading fail.

### Semantic HTML and XML assertions

Use `assert_html_equal` and `assert_html_not_equal` for complete fragments. Use `assert_in_html` and `assert_not_in_html` for subtrees or sequences of sibling elements. For a substring inside text nodes, use `parse_html(source)?.count_text(needle)`. This skips tag and attribute names. Each assertion fails with `ClientIssue.Assertion` and accepts a final optional message prefix.

```blood
let snippet = "<input type='checkbox' checked>"
briar.assert_html_equal(snippet,"<INPUT checked='checked' type='checkbox' />")?
briar.assert_in_html(snippet,form_html,.Some(1))?
response.assert_html("<strong>Saved</strong>",.Some(1),200)?
```

Here `response` is a `ClientResponse`. For a standalone `HttpResponse` use `reply.assert_contains(snippet,.Some(1),200,true)`. The fourth argument selects HTML comparison. Both methods check the status before parsing. Normalization includes element and attribute name casing, class token order, boolean attributes, whitespace, comments and HTML entities. Script and style bodies retain literal character references.

For XML use `assert_xml_equal`, `assert_xml_not_equal` or `parse_xml_fragment`. Element names and attribute names are case-sensitive. Comparison keeps element order, sorts attributes and combines direct text nodes for each parent. It ignores comments, processing instructions and CDATA in the same way as Django’s test helper. The parser recognizes numeric references and the five predefined XML entities, rejects internal DTD subsets and never fetches external resources.

These parsers serve structural comparisons. They implement neither browser layout and error recovery nor complete XML grammar, namespace or schema validation. Keep diagnostic output out of rendered pages. Limits per input are 4 MiB, 100,000 nodes, 128 nested elements and 256 attributes per element. Parsing returns `MarkupError.Syntax(message,line,column)` or `MarkupError.Limit`.

### Form validation assertions

Use `PresentedForm.assert_error` for one message and `assert_errors` for an exact, ordered list including duplicates. Pass `.None` to check non-field errors. On a `PresentedFormSet`, supply the optional row index first. Both arguments must be `.None` to check errors on the formset itself. An unbound form, missing field or invalid row index fails the assertion.

```blood
form.assert_error(.Some("email"),"Enter a valid email address.")?
form.assert_errors(.None,[])?
group.assert_errors(.Some(0),.Some("title"),["This field is required."])?
group.assert_errors(.None,.None,[])?
let email = briar.FormField { name: "email", kind: .Email }
email.assert_output([("a@b.org",.Text("a@b.org"))],[("abc",["Enter a valid email address."])])?
```

`FormField.assert_output` checks valid input against typed `FormValue` results and invalid input against error lists on both required and optional copies. It checks missing and empty strings separately. The optional empty result defaults to `.Text("")`. Supply `.Null` as the third argument for an integer field.

### Capturing template use

```blood
let capture = briar.TemplateCapture.new(engine)
let start = capture.checkpoint()
let page = capture.render("items.html",context)?
capture.assert_used("base.html",start,.Some(1))?
capture.assert_not_used("empty.html",start)?
```

The capture traces successful renders on a private copy of the engine, including named includes and inherited templates. `names()` returns all captured names in order. Save several checkpoints for nested scopes. Omitting the checkpoint includes all prior renders. Capture is explicit and scoped to `capture.render`. It cannot inspect unrelated client requests.

### Checking database rows

```blood
let query = model.objects()
query.order_by("name",false)
let sample = query.sample(mut db,["name"])?
sample.assert_flat(["Ada","Ben"])?
sample.assert_rows([["Ben"],["Ada"]],false)?
```

A `QuerySample` executes the query once. Omit the projection to include the primary key and all model fields. `ManyToMany.sample(mut db,owner_id)` uses the through table and keeps repeated links. Rows have the same string representation as `QuerySet.values`, including the empty string for SQL NULL. Use `QuerySet.select` directly for assertions that distinguish nulls and empty strings.

`assert_rows` checks all cells. `assert_flat` expects a single column. `assert_transformed(expected,transform)` accepts a `fn([str]) -> str` to project each row. Comparisons default to ordered equality. Expecting more than one ordered result from a query without explicit ordering raises `ClientIssue.Invalid`. Pass `false` after the expected rows or transform to ignore ordering while retaining duplicate counts. Set `sample.max_diff = .None` to see the full diff instead of the default 640-character limit.

### Verification and limits

From `framework`, run `blood test --frozen --engine native client*tests.blood`. The test ports use actual in-process routes and fixtures adapted from the Django suite. Two 307/308 cases are marked related because the HTTP transport rejects TRACE requests with bodies. A separate CSRF comparison is marked related because automatic token issuance still enforces gateway checks. There is no Python object identity, template signal capture or asynchronous event loop emulation.

## Library boundary

The [application checks](../scripts/check_apps.py) generate a fresh Notebook workspace and add [three consumer tests](../scripts/consumer_tests.blood) only in that disposable copy. The tests import Briar like an application would. They exercise session-backed notifications across database reads, cached counts, humanize templates, page links, conditional responses and query dictionaries. The normal generator includes the two Notebook-specific tests.

## Redirects in get, post and request

Redirect following defaults to false. With `true`, the client resolves same-origin relative or absolute locations, strips fragments, sends cookies for the new path and records `(target, status)` entries in `client.redirects`. The final request target is `client.path`. A 301 or 302 after a POST becomes a GET. A 303 becomes a GET except for HEAD. A 307 or 308 preserves the method and body. Set `client.max_redirects` to override the default limit of ten.

`briar.TestClientError` distinguishes malformed targets, reserved headers, missing CSRF inputs, cross-origin redirects and redirect-limit failures. The token reader expects Briar's generated hidden input syntax. For custom markup, supply the token directly through `post`. Cookie expiration follows the supplied clock. Use `std.sys.Clock.Test` and `std.sys.Clock.TestControl.advance` for deterministic expiry tests.

See the [native client tests](../framework/client_tests.blood) for additional examples. Use the [real HTTP and browser checks](../compatibility/README.md) to cover network behavior, form interactions and rendering.
