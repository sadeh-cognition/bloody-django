# Requests and views

A Blood application provides a `briar.Site`. Its `patterns()` declares an ordered list of routes. Its `respond(req)` chooses a view for the resolved route name and returns an `http.Response`. The [Notebook generator](../framework/starter/site.in) has a complete example in its own package.

## URL configuration

```blood
let routes = [
    briar.route("articles:special", "/articles/2003/", [.Get]),
    briar.route("articles:year", "/articles/<int:year>/", [.Get]),
]
let url = briar.reverse(routes, "articles:year", [("year", "2015")]) ?? "/"
let result = briar.resolve(routes, url)
```

The first match wins. Matching `/articles/2003/` selects the literal. Other matching years arrive as unsigned decimal strings. The supported converters are `int`, `str`, `slug`, `uuid` and a final `path`. Converters occupy a complete segment. The integer range is bounded by `u64`. Named reversal encodes the path once. The request dispatcher decodes the path before matching. Pass a decoded path to `resolve` directly.

For a group of routes, call `briar.include(mut routes, "/blog/", children, "blog")`. The group name prefixes the child names, so `detail` becomes `blog:detail`. Supply defaults to the group or call `Route.with_defaults` on an individual route. Attach a `PathConverter` with `Route.with_converter`. Both its decode and encode callbacks return an optional string. Returning `.None` lets the next route compete. To reverse positionally, pass an empty list of keyword pairs and the positional values as the fourth argument to `reverse`.

Use `briar.re_path` for regular expressions. [Automatic URL reversal](url-reversing.md) handles common groups, parameters and repetitions. For a custom reverse path, supply an explicit template in the fourth argument. Use a literal prefix with `include` or a regex prefix with `include_regex`. Use trusted patterns and review [names, captures and reverse examples](../framework/urlpatterns_tests.blood). The engine and value types differ from Python's.

GET also allows HEAD. A path with an unsupported method gets 405. A missing slash can trigger a 301 redirect for GET or HEAD when the slash-terminated route exists. Use `briar.redirect_to("/local/path/")` for local 302 redirects.

## Request data

| Member | Description |
| --- | --- |
| `req.match_info.name`, `req.match_info.args.get("id")` | Resolved name and converted path values |
| `req.query`, `req.post` | QueryDict with ordered `entries()`, `get`, `getlist` and `urlencode` |
| `req.files`, `req.files_by_field()` | Multipart files in arrival order or grouped by field name |
| `req.headers()` | Case-insensitive HTTP metadata with `get`, `require`, `keys` and `items` |
| `req.header("Accept")`, `req.cookie("sessionid")` | Optional header or cookie value |
| `req.body`, `req.json<T>()?` | Owned request bytes and typed JSON decoding |
| `req.csrf_token`, `req.csrf_secret` | Masked form token and cookie secret |
| `req.origin`, `req.secure`, `req.language` | Configured canonical origin or validated request origin, scheme flag and Accept-Language header |

For repeated keys, `get` returns the last value. `getlist` retains all values in submission order. A missing key returns `.None` and a blank key value returns `.Some("")`. URL-encoded forms require UTF-8 when a charset is declared. The decoder uses a Latin-1 fallback for malformed raw bytes and replaces invalid percent-decoded UTF-8 with the Unicode replacement character.

The query and form dictionaries are read-only by default. Replace direct access to the old `pairs` field with `entries()`. Make a writable copy with `mutable_copy()` before calling `set`, `setlist`, `appendlist`, `update`, `pop`, `popitem` or `clear`. Mutations on the request value fail with `QueryError.Immutable`. Use `items()` for final values and `lists()` to preserve repeated keys. `urlencode(safe)` accepts optional safe characters.

For an HTML form, place `req.csrf_token` in the context under `csrf_token`, render `{% csrf_token %}`, and wrap the response with `briar.add_csrf_cookie(response, req.csrf_secret, req.secure)`. Unsafe requests must supply a matching token as a form field or `X-CSRFToken` header. The gateway checks allowed hosts, body size, field count and request origin before calling the application. See [CSRF processing and session adapters](csrf.md).

Set `Settings.csrf_header` to replace the default header name. `Settings.trusted_origins` takes origins including scheme and any explicit port. A pattern like `https://*.example.com` trusts the base domain and its subdomains. Keep it empty unless those applications share the same trust boundary. The gateway accepts legacy masked cookies. [Token comparison](../framework/csrf.blood) uses [libsodium](https://doc.libsodium.org/helpers) through `briar.PasswordEngine`. Provide this service alongside `std.sys.Host` at the program or test root, including for the test client.

## Host validation

The live gateway validates the Host header against `Settings.allowed_hosts`. Use lowercase or uppercase DNS names, IPv4, or bracketed IPv6 addresses. A pattern like `.shop.test` matches the domain and its subdomains. A single trailing dot on an incoming DNS name is ignored for comparison. Ports must be decimal and in the range 1 through 65535. `*` allows any syntactically valid host. Keep a specific allowlist for applications that build absolute links. The default remains localhost and 127.0.0.1.

`split_domain_port` returns the normalized domain and port, or two empty strings on invalid input. A `RequestAuthority` adapter resolves the server name and port if Host is absent. Its `get_host(allowed_hosts, debug)` validates and returns the original spelling, with a local-only fallback when the list is empty and debug is true. Both forwarded options default to false. Only populate them with values supplied by a trusted proxy. The live gateway ignores forwarded host and port headers. `proxy_settings` continues to require the exact configured HTTPS authority.

## Reading the request body

`WebRequest` already contains the buffered body, immutable POST values and uploads. The gateway checks size and field limits and rejects malformed forms before calling a view. For tests or other transports, `RequestBody` provides lazy form parsing over an existing byte buffer. Both paths use the same [form decoder](../framework/request_body.blood).

```blood
let r = briar.RequestBody.new(.Post,"application/x-www-form-urlencoded","tag=a&tag=b")?
let original = r.body()?
let prefix = r.read(3)
let tags = r.post()?.getlist("tag")
assert std.bytes.eq(original,"tag=a&tag=b")
assert std.bytes.eq(prefix,"tag")
assert tags == ["a","b"]
```

- `read(n)`, `readline(n)` and `readlines()` share a cursor. A declared length shorter than the buffer hides the remaining bytes. Use `briar.LimitedStream.new(buffer,limit)` for just the byte cursor.
- Call `body()` first to cache the entire payload before a partial read. Reading first makes `body()` fail with `.RawPostData` and leaves the form empty. URL-encoded POST parsing caches the body automatically.
- Reading multipart fields through `post()`, `files()` or `get_files(name)` consumes the uncached stream. Request the body first if you also need the raw bytes. Non-form content stays available.
- `RequestBody.new` accepts a fourth argument for content length followed by maximum field and byte counts. Defaults are the supplied length, 1,000 fields and 1 MiB. It copies at most the allowed bytes. This API has no socket reader or disk spool.

### Separate form and file limits

`Settings.request_limits` accepts a `RequestLimits` value. The defaults are 1,000 fields, 100 files and 2,621,440 bytes of form data. Setting one budget to `.None` turns off just that check. The separate hard caps of 1 MiB per body and 1,000 total parts still apply by default, including to files. Repeated names count individually.

For multipart POST, the memory budget counts each text field's original byte length, the number of characters in its name and two delimiter bytes. Explicitly requesting the raw body charges its declared length, including files. The gateway returns 400 for excess field or file counts. The separate hard caps on all multipart parts and body size take precedence and return 413. `limits.query(raw)` checks the field count on query strings. The final parameter to `RequestBody.new` accepts the same budgets. `RequestBody.from_environ(method,content_type,bytes,length,limits)` also accepts a decimal string length, using a zero-length stream for an empty length.

For [multipart uploads](../framework/upload.blood), the gateway permits binary, 8bit and MIME base64 transfer encodings. Each part's headers including the blank line must fit in 1 KiB. A malformed base64 file returns HTTP 400. A malformed base64 text field keeps its original value. UTF-8 extended names and filenames are accepted in quoted or unquoted form. Store uploads under server-selected keys.

The fifth argument to `parse_multipart` can replace the default file receiver. Its signature is `fn(mut std.bytes.Bytes,[u8])`. Each call gets up to 65,536 decoded bytes and the destination for one file. This processes chunks of a buffered request. Data can still fail validation later in the submission. Defer durable writes until the entire request succeeds.

## Content negotiation

`req.get_preferred_type(["text/html", "application/json"])` returns a matching offer or `.None`. Use `req.accepts("application/json")` for one offer. The parser combines repeated Accept fields, treats an absent field as `*/*`, and distinguishes it from an empty field. It considers quality, media parameters, wildcard specificity and offer order. The helpers decline matches on a parse error. Call `req.accept_header()` directly to inspect the error or reuse one parsed header.

When the response depends on Accept, call `patch_vary_headers(response, ["Accept"])` on all paths, including a 406 response. The [example tests](../framework/media_tests.blood) exercise this with a site provider and test client.

`parse_header_parameters` reads quoted parameters and extended UTF-8, ASCII and Latin-1 values. Parsing is bounded to 512 media ranges and 127 parameters per range. `content_disposition_header` constructs an inline or attachment field with an optional filename. Treat incoming filenames as untrusted display text and apply storage rules independently.

## Redirect targets and identifiers

`url_has_allowed_host_and_scheme(target, ["app.example"], true)` accepts relative links and HTTPS links to the listed authorities. It checks whole host and port strings, caps targets at 2,048 characters and rejects credentials, backslashes, controls and unsupported schemes. The authority parser accepts ASCII DNS labels and optional numeric ports. This is separate from the incoming Host allowlist. `is_same_domain` supports a leading dot for subdomains. `escape_leading_slashes` escapes the second slash of a path beginning with two slashes.

`int_to_base36` encodes a nonnegative signed 64-bit identifier. `base36_to_int` bounds input to 13 bytes and rejects overflow. `urlsafe_base64_encode` and `urlsafe_base64_decode` operate on unpadded URL-safe values. Neither representation authenticates its contents.

## Middleware and concurrency

Wrap a site with service layers. In Polls, `RequestIds` attaches a generated response ID and `ContentPolicy` adds a content security policy. The [middleware source](../framework/middleware.blood) shows how a layer delegates to the inner site's patterns and response. The gateway applies common security headers to rejected requests as well as successful results.

`briar.run_server(port, settings)?` runs the application on a loopback HTTP reactor. `briar.run_concurrent(port, settings, count)?` dispatches buffered requests to a bounded worker pool and drains on termination. Provide `std.tasks.Tasks = std.tasks.PoolTasks` for worker execution. Site dependencies must support sharing. See [the executable entry point](../framework/main.blood).

```sh
BRIAR_WORKERS=4 bash scripts/demo.sh
```

The sample serializes SQLite operations with an advisory file lock when workers are enabled. That protects this app's writer and limits its parallelism. Long password and database operations can still hold up other requests. The server buffers responses and request bodies. Streaming uploads, streaming views and Django's ASGI/WSGI interfaces are outside this implementation.

## HTTP validators and compression

[SecurityPolicy](../framework/transport_security.blood) controls HSTS, HTTPS redirection and exemptions, frame options, content sniffing, referrer policy and opener policy. Configure it through `Settings.policy`. The gateway keeps headers explicitly supplied by a view. See [the HTTPS test profile](operations.md#local-https-verification) before enabling TLS proxy mode.

For handlers that change data, call `req.conditions().precondition(req.method, etag, modified)` inside the transaction before writing, using the current entity tag and HTTP modification date. If this returns `.Some(reply)`, return that response immediately. Only `.None` allows the operation to continue. Attaching [condition headers](../framework/conditional.blood) after a write cannot undo a failed precondition.

`briar.ConditionalGet` processes buffered GET responses, generates opaque BLAKE3 validators for eligible bodies and preserves existing tags. The digest differs from Django's, so cached tags are implementation-specific. [Vary helpers and gzip](../framework/response_filters.blood) combine case-insensitive header names, preserve wildcard variation, and weaken strong entity tags on compression. For public, nonpersonalized responses, layer `briar.GZip` outside `briar.ConditionalGet`. Body length is computed by the HTTP writer. The layer skips requests with cookies or authorization and responses setting cookies or declaring private, no-store or no-transform directives. Keep secrets and sensitive content off compressed routes. This is an opt-in API for buffered responses. Polls does not globally enable compression.

## Pagination

Order a QuerySet first, then call `query.get_page(mut db, 50, "2")?`. The response contains `rows`, `count` and a `range` with `has_next()`, `has_previous()` and one-based `start_index()` and `end_index()`. A fourth argument merges a small final page into its predecessor. Use `page_range(total, size, number)?` when invalid page numbers should raise a typed error.

## Reusable query views

The [Notebook application](../framework/starter/site.in) has a working example of a paginated archive and a detail view. Both take a QuerySet, a template collection and a context. Apply access rules to the QuerySet before calling the view. Only the selected columns are passed to the template. The following code belongs in a GET or HEAD handler with an open database, the Notebook model and a template named `archive`.

```blood
let query = Note.model().objects()
query.order_by("id", true)
let listing = briar.ListView {
    template: "archive", columns: ["id", "text"], paginate_by: 10,
}
return listing.render(req, mut db, query, templates, briar.Context.new())?
```

The list view supports named URL and query parameters, `last`, orphans, an empty first page and strict 404 responses for invalid page numbers. The default list name is `object_list`. With pagination, templates can access `paginator.count`, `paginator.num_pages`, `is_paginated`, `page_obj.number`, previous and next flags and numbers, and start and end indexes.

`DetailView` looks up the `id` URL argument in the primary key by default. Change `argument` and `lookup` to select another unique column. Missing or hidden objects return 404. More than one match is a configuration error. The default context includes keys such as `object.id`. Both views reject distinct projections. Detail views also reject sliced queries. These are native Blood value types. They use composition and do not implement Python's class hierarchy.

The [date archive guide](archives.md) shows how to select a year, month, week or day, link to adjacent periods and restrict a detail view by publication date.

## Request collections

Use `req.headers().get("user_agent")` for the same field as `req.header("User-Agent")`. The header collection reads the transport's values, keeps one value per name and skips literal underscore names to avoid confusing them with dash-separated names. For an existing environment mapping, `HttpHeaders.from_environ` selects `HTTP_*`, `CONTENT_TYPE` and `CONTENT_LENGTH` keys. This is a metadata adapter. Briar's native server handles the requests.

`req.post.multi()` and `req.query.multi()` produce an owned [multi-value dictionary](utilities.md#ordered-collections). To select repeated uploaded files use `req.files_by_field().getlist("attachments")`. The grouped dictionary owns its data, including each file's bytes. Use `req.files` directly when a copy is unnecessary.

## Generic views

A `View` dispatches a request to a configured handler. Register its methods with the route. GET supplies a default HEAD handler. OPTIONS reports the supported methods unless explicitly overridden.

```blood
priv fn hello(_req: briar.WebRequest) -> http.Response {
    http.Response.ok("Hello")
}

priv fn greeting() -> briar.View {
    briar.View { get: .Some(hello) }
}
```

Include `briar.route("hello","/hello/",greeting().methods())` in the site and call `greeting().dispatch(req)` in its response handler. The callback type here is a pure function. Database-backed handlers can use the site's providers and call the list or detail API directly.

- `TemplateView` adds named URL arguments and then `extra_context` to an initial context. Call `render(req,templates,briar.Context.new())?`. Configure `template_name` and optionally `content_type`.
- `RedirectView` accepts a local path such as `/archive/%(year)d/`, or a `pattern_name` to reverse with route arguments. Call `dispatch(req,routes)`. String substitutions are escaped as URL components. Set `permanent` for 301 or `query_string` to carry the raw query forward. An unconfigured target returns 410. External destinations are rejected.
- `ListView` and `DetailView` expose the selected data via `object_list` or `object` and an alias. For model name `book` the aliases default to `book_list` and `book`. Supply `context_name` to override the alias. Without an explicit template, `app_label`, `model_name` and `template_suffix` select a name such as `library/book_detail.html`. The table name supplies the model name by default.
- Detail lookup accepts the configured primary argument or a slug via `slug_argument` and `slug_field`. Set `query_pk_and_slug` to require both values. Keep visibility and authorization filters on the base query.

## Concurrent reads and deadlines

Blood handlers can run several operations concurrently using `all` and scoped tasks. Provide `std.tasks.Tasks = std.tasks.PoolTasks`, register your site, then wrap it with `briar.ReadDeadline(std.time.seconds(2))`. The [tested example](../framework/deadlines_tests.blood) joins two child operations and checks that a cancelled request leaves the next one usable. The layer applies to GET and HEAD and returns HTTP 504 when the budget expires. It skips other methods.

Cancellation is cooperative. Blocking code may run past its deadline, and the scope waits for children to stop. Use the worker server to avoid holding up the reactor while waiting. This is native task concurrency with buffered replies, without Python coroutines or an ASGI adapter.
